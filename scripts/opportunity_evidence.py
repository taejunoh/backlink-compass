"""Rank citation prospects from the exact public source snapshots already audited."""
import json
import re
from urllib.parse import urljoin, urlsplit

if __package__:
    from . import audit, free_report, ideas, mentions, prospects, verify_links
else:
    import audit
    import free_report
    import ideas
    import mentions
    import prospects
    import verify_links

# These are page claims. Neither a form submission nor an AI answer is tested.
SUBMIT = re.compile(r"\b(?:submit|suggest|add (?:a |an |your )?(?:site|app|tool|listing|product|project))\b"
                    r"|등록(?:하기| 신청| 요청)|(?:앱|사이트|서비스|프로젝트|도구)\s*(?:제출|등록)", re.I)
CLAIMS = {
    "free": r"\bfree (?:directory )?(?:listing|submission)s?\b|\bsubmit(?: your \w+)? (?:for )?free\b"
            r"|무료\s*(?:등록|제출)|(?:제출|등록)\s*무료",
    "paid": r"\bpaid (?:listing|submission)s?\b|(?:submission|listing) fee\s*[:=-]?\s*[$€£₩]\d"
            r"|유료\s*(?:등록|제출)|(?:제출|등록)\s*유료",
    "closed": r"(?:submissions? (?:are )?closed|not accepting submissions|등록 마감|등록 중단|제출 마감)",
    "login": r"(?:sign in|log in|register) to submit|account required to submit|로그인 후 (?:등록|제출)",
    "policy": r"(?:outbound |listing |external )?links? (?:are |use )?(?:no[ -]?follow|do[ -]?follow|sponsored)"
              r"|(?:no[ -]?follow|do[ -]?follow|sponsored) links?|(?:노팔로우|두팔로우)\s*링크",
}
SIGNALS = {
    "research": r"\b(?:statistics|benchmark|survey|dataset|methodology)\b|통계|벤치마크|설문|조사 방법",
    "comparison": r"\b(?:alternatives?|comparison|versus|vs)\b|대안|비교",
    "guide": r"\b(?:faq|how to|tutorial|guide)\b|자주 묻는|사용법|가이드",
}
REGIONS = {"main", "article", "aside", "footer", "header", "nav"}
CHROME = {"nav", "header", "footer", "aside"}


class Page(mentions.BodyText):
    """Keep visible anchors and their semantic region alongside the mention text."""
    def __init__(self):
        super().__init__()
        self.regions = []
        self.links = []
        self.current = None
        self.base = None

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        props = dict(reversed(attrs))
        if tag == "base" and self.base is None and "href" in props and (
                not self.hidden or self.hidden == ["head"]):
            self.base = props["href"] or ""
        if self.hidden:
            return
        if tag in REGIONS:
            self.regions.append(tag)
        if tag == "a":
            self.current = None
            if props.get("href"):
                place = next((x for x in reversed(self.regions) if x in CHROME),
                             self.regions[-1] if self.regions else "body")
                self.current = []
                self.links.append((props["href"], place, (props.get("rel") or "").lower().split(),
                                   self.current))
                if props.get("aria-label"):
                    self.current.append(props["aria-label"])
        if tag == "img" and self.current is not None and props.get("alt"):
            self.current.append(props["alt"])

    def handle_endtag(self, tag):
        if not self.hidden:
            if tag in self.regions:
                del self.regions[len(self.regions) - 1 - self.regions[::-1].index(tag):]
            if tag == "a":
                self.current = None
        super().handle_endtag(tag)

    def handle_data(self, text):
        if self.current is not None and not self.hidden:
            self.current.append(text)
        super().handle_data(text)

    def anchors(self, source):
        base = urljoin(source, (self.base or "").strip())
        for href, place, rel, parts in self.links:
            try:
                url = urljoin(base, href.strip())
                host, _ = verify_links.endpoint(url)
            except ValueError:
                continue
            # Avoid persisting query tokens or fragment data from arbitrary links.
            clean = urlsplit(url)._replace(query="", fragment="").geturl()
            yield host, url == clean, dict(href=clean, placement=place, rel=sorted(set(rel)),
                             anchor=" ".join(" ".join(parts).split())[:120])


def directory(text, route):
    evidence = {}
    for name, pattern in CLAIMS.items():
        for match in re.finditer(pattern, text, re.I):
            before = text[max(0, match.start()-28):match.start()]
            if not re.search(r"\b(?:not|no|never|without) (?:a |any )?$", before, re.I):
                evidence[name] = text[max(0, match.start()-22):match.end()+28]
                break
    prices = [key for key in ("free", "paid") if key in evidence]
    fee = "mixed" if len(prices) == 2 else prices[0] if prices else "unknown"
    return dict(fee=fee, route=route, evidence=evidence,
                status="closed" if "closed" in evidence else "route" if route else "unknown")


def assess(row, markup, topics, rivals, site, known, listed, language):
    page = Page()
    page.feed(markup)
    page.close()
    text = " ".join(" ".join(page.chunks).split())
    origin = row["final_url"]
    source_hosts = [audit.http_host(u) for u in (row["url"], origin)]
    own, refs, route = [], {}, None
    for host, exact, link in page.anchors(origin):
        if prospects.scope_match(host, [site]):
            own.append(link)
        for rival in rivals:
            if prospects.scope_match(host, [rival]):
                # One representative per competitor, preferring contextual links.
                if rival not in refs or refs[rival]["placement"] in CHROME:
                    refs[rival] = link
        if exact and not route and SUBMIT.search(link["anchor"]) and prospects.scope_match(
                host, [prospects.domain(source_hosts[-1])]) and link["href"] != origin:
            route = link["href"]
    info = directory(text, route)
    if not (listed or route or info["evidence"].keys() - {"policy"}):
        info = None
    relevance = [t for t in topics if re.search(r"(?<!\w)" + re.escape(t) + r"(?![a-z0-9])", text, re.I)]
    editorial = [link for link in refs.values() if link["placement"] not in CHROME]
    unlinked = row["state"] == "unlinked" and not row.get("ambiguous")
    if own or row["state"] == "linked":
        status = "linked"
    elif any(prospects.scope_match(h, [site, *rivals, *known]) for h in source_hosts):
        status = "excluded"
    elif info and (info["fee"] == "paid" or info["status"] == "closed"):
        status = "blocked"
    elif info and (info["fee"] != "free" or not route):
        status = "review"
    elif unlinked or editorial or (info and relevance):
        status = "candidate"
    else:
        status = "review"
    components = {
        "mention": 4 if unlinked else 0,
        "rivals": 2 * len(editorial),
        "topic": 2 if relevance else 0,
        "article": int(any(l["placement"] in ("main", "article") for l in editorial)),
        "qualified": -1 if editorial and all(set(l["rel"]) & {"sponsored", "ugc", "nofollow"}
                                             for l in editorial) else 0,
        "route": 2 if info and route and info["fee"] == "free" else 0,
        "effort": -1 if info and "login" in info["evidence"] else 0,
    }
    # Require both a real editorial citation and a visible content format.
    asset = None
    if editorial and status == "candidate":
        for kind, pattern in SIGNALS.items():
            signal = re.search(pattern, text, re.I)
            if signal:
                topic = next(iter(relevance), None) or editorial[0]["anchor"] or next(iter(refs))
                title, inputs, output, effort, value, test = ideas.brief(kind, topic)[language == "ko"]
                asset = dict(kind=kind, signal=signal.group(), title=title.format(topic=topic),
                             input=inputs, output=output, effort=effort, value=value, test=test,
                             source_url=origin, cited=editorial[0]["href"])
                break
    return dict(url=origin, state=status, directory=info, citations=refs, target_links=own[:5],
                overlap=len(refs) >= 2 and not own and row["state"] != "linked",
                components=components, score=sum(components.values()), topics=relevance, asset=asset)


def analyze(result, discovery, folder, rivals, known):
    roots = list(dict.fromkeys(prospects.domains(list(rivals))))
    site = prospects.domain(result["site"])
    topics = [x.strip() for x in discovery.get("topics", []) if isinstance(x, str) and 1 < len(x.strip()) <= 80][:12]
    directories = {u for u in discovery.get("directories", []) if isinstance(u, str)}
    cache = folder / "checks"
    pages, unknown = [], []
    rows = (result.get("mentions") or {}).get("pages", [])
    snapshots = {}
    if rows and (cache / "mentions.json").is_file():
        snapshots = {p["url"]: p for p in json.loads((cache / "mentions.json").read_text(encoding="utf-8"))["pages"]}
    for row in rows:
        obs = snapshots.get(row["url"], {})
        if row["state"] in ("unknown", "own") or not obs.get("html") or obs.get("status") != 200:
            unknown.append(row["url"])
            continue
        try:
            page = assess(row, audit.snapshot(cache, obs["html"]), topics, roots, site,
                          known, row["url"] in directories, result["language"])
        except (ValueError, AssertionError, RecursionError, OSError):
            unknown.append(row["url"])
            continue
        pages.append(page)
    pages.sort(key=lambda p: (-p["score"], p["url"]))
    priority = list(dict.fromkeys(p["url"] for p in pages if p["state"] == "candidate"))
    return dict(pages=pages, unknown=unknown, priority=priority,
                checked_at=result["checked_at"], rivals=roots)


def render(data, language):
    ko = language == "ko"
    def t(en, kr):
        return kr if ko else en
    safe = free_report.text
    labels = dict(candidate="후보", excluded="기존·제외", linked="기존 링크", review="검토 필요", blocked="유료·마감",
                  mixed="무료·유료 혼합", free="무료", paid="유료", unknown="미확인", route="등록 경로",
                  closed="마감", login="가입·로그인", policy="링크 정책", mention="언급", rivals="경쟁사 본문 링크",
                  topic="주제", article="본문 영역", qualified="링크 속성", effort="가입 부담")
    def label(key):
        return labels.get(key, key) if ko else key
    pages = data["pages"]
    lines = ["", "## " + t("Public citation prospects", "공개 인용 후보"),
             t("Sampled HTML only. Scores rank review effort and fit. AI citations and approvals are unverified.",
               "공개 HTML 표본만 사용했어요. 점수는 검토 부담과 적합도를 반영하며 AI 인용과 등록 승인은 미확인 상태예요."),
             t("Pages checked", "확인 페이지") + f" {len(pages)} · " + t("Unknown", "미확인") +
             f" {len(data['unknown'])} · " + t("Pages citing multiple rivals without a target link", "경쟁사 둘 이상 인용, 대상 링크 없음") +
             f" {sum(p['overlap'] for p in pages)}"]
    if not data["priority"]:
        lines.append(t("No ranked leads in this sample.", "이 표본에서 순위를 매길 후보가 없어요."))
    ranks = {url: n for n, url in enumerate(data["priority"], 1)}
    for p in pages:
        if not (p["directory"] or p["citations"] or p["state"] == "candidate"):
            continue
        prefix = f"#{ranks[p['url']]} " if p["state"] == "candidate" else ""
        lines.append(f"- {prefix}{label(p['state'])} · {safe(p['url'])}")
        if p["topics"]:
            lines.append("  - " + t("Topic match", "관련 주제") + " · " + safe(", ".join(p["topics"])))
        if prefix:
            terms = ", ".join(f"{label(k)} {v:+d}" for k, v in p["components"].items() if v)
            lines.append(f"  - {t('Score', '점수')} {p['score']} ({terms})")
        for host, ref in p["citations"].items():
            rel = " ".join(ref["rel"]) or t("none observed", "표기 없음")
            lines.append(f"  - {safe(host)} · {safe(ref['href'])} · {ref['placement']} · rel={safe(rel)}")
        info = p["directory"]
        if info:
            lines.append("  - " + t("Listing fee", "등록비") + " · " + label(info["fee"]) +
                         " · " + label(info["status"]) + " · " + safe(info["route"] or label("unknown")))
            for key, proof in info["evidence"].items():
                lines.append(f"  - {label(key)} · {safe(proof)}")
            if "policy" not in info["evidence"]:
                lines.append("  - " + t("Link policy unknown", "링크 정책 미확인"))
        asset = p["asset"]
        if asset:
            lines.append("  - " + t("Possible AI citation source and asset", "AI 인용 가능 출처와 자료 제안") +
                         f" · {safe(asset['signal'])} → {safe(asset['title'])}")
            lines.append("  - " + safe(asset["input"]) + " → " + safe(asset["output"]) + " · " +
                         safe(asset["effort"]) + " · " + safe(asset["value"]) + " · " + safe(asset["test"]))
    for url in data["unknown"]:
        lines.append(f"- {label('unknown')} · {safe(url)}")
    return lines
