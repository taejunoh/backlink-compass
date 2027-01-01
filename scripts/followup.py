"""Read-only listing checks, opt-in directory reuse and comparable dated cohorts."""
from datetime import date
from urllib.parse import urlsplit
import re

if __package__:
    from . import audit, compare_snapshots, free_report, mentions, outreach_tracker, project, prospects
else:
    import audit
    import compare_snapshots
    import free_report
    import mentions
    import outreach_tracker
    import project
    import prospects


def _public(row):
    """Never expand a tracker entry into guessed URLs or copy private fields."""
    url = row.get("url")
    if not url or row["status"] != "published":
        return False
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.hostname == parts.netloc
            and prospects.domain(audit.http_host(url)) == row["domain"]
            and "?" not in url and "#" not in url)


def _listings(history, peers, site):
    if history is None:
        if peers:
            raise ValueError("directory reuse requires a destination project")
        return {}, {}, {}
    profile = project.validate(project.read(history / "config.json"))
    if profile["site"] != site:
        raise ValueError("directory project site mismatch")
    own = {r["domain"]: r for r in outreach_tracker.directories(history)}
    blocked = outreach_tracker.blocked(history) | set(profile["existing"]) | {prospects.domain(site)}
    runs = project.history(history)
    if runs:
        last = project.read(runs[-1] / "run.json")
        blocked.update(last.get("gsc_hosts", []))
        for row in (last.get("baseline") or {}).get("pages", []):
            if row["state"] == "live":
                blocked.update(prospects.domain(audit.http_host(row[k])) for k in ("url", "final_url") if row.get(k))
    opted = {e["domain"] for path in [history, *peers] for e in outreach_tracker.history(path)
             if e["event"] == "opt_out"}
    shared = {}
    for peer in peers:
        if not (peer / "outreach.sqlite3").is_file():
            raise ValueError("expected a peer project with a directory tracker")
        peer_site = None
        if (peer / "config.json").is_file():
            other = project.validate(project.read(peer / "config.json"))
            peer_site = other["site"]
            if prospects.domain(peer_site) == prospects.domain(site):
                raise ValueError("expected a different peer site")
        for record in outreach_tracker.directories(peer):
            domain = record["domain"]
            if (_public(record) and not prospects.scope_match(domain, blocked | opted)
                    and record["date"] >= shared.get(domain, ("",))[0]):
                shared[domain] = record["date"], record["url"], peer_site
    own = {d: r for d, r in own.items() if not prospects.scope_match(d, opted)}
    return own, shared, profile


def sources(history, peer_paths, site):
    """The caller applies the same safe URL policy and page budget as discovery."""
    own, shared, _ = _listings(history, peer_paths, site)
    return [r["url"] for r in own.values() if _public(r)] + [row[1] for row in shared.values()]


def _windows(history, day, current):
    """Use actual observations, not carried-forward baselines. Match source URLs."""
    snapshots = []
    if history:
        for path in reversed(project.history(history)):
            age = (day - date.fromisoformat(path.name)).days
            if age < 7:
                continue
            saved = project.read(path / "run.json")
            if saved.get("audit"):
                snapshots.append((age, path.name, saved["audit"]))
                if age >= 30:
                    break
    result = []
    for days in (7, 14, 30):
        window = {"days": days, "status": "no_baseline"}
        result.append(window)
        prior = next((s for s in snapshots if s[0] >= days), None)
        if prior is None:
            continue
        age, stamp, before = prior
        window.update(baseline_date=stamp, elapsed_days=age)
        old = compare_snapshots.pages_by_url(before, current["site"])
        new = compare_snapshots.pages_by_url(current, current["site"])
        shared = old.keys() & new.keys()
        matched = sorted(u for u in shared if "unknown" not in (old[u]["state"], new[u]["state"]))
        window.update(matched=len(matched), unavailable=len(shared)-len(matched),
                      omitted=len(old)-len(shared), additional=len(new)-len(shared))
        if not matched:
            window.update(status="no_overlap")
            continue
        def sample(rows):
            return {"site": current["site"], "pages": [rows[u] for u in matched]}
        changes = compare_snapshots.compare(sample(old), sample(new))
        window.update(status="compared", live_before=sum(old[u]["state"] == "live" for u in matched),
                      live_after=sum(new[u]["state"] == "live" for u in matched),
                      gone=[u for u in changes["gone"] if old[u]["state"] != "gone"],
                      **{k: changes[k] for k in ("new", "lost", "changed")})
    return result


def _state(page, domain):
    if not page:
        return "not_checked"
    if page["state"] == "unknown":
        return "unknown"
    if prospects.domain(audit.http_host(page.get("final_url") or page["url"])) != domain:
        return "redirected"
    if page["state"] == "gone":
        return "gone"
    if page["links"]:
        return "live"
    if page.get("alternate_links"):
        return "alternate"
    return "missing"


def _listing(record, page, previous):
    entry = {k: record[k] for k in ("domain", "status", "date")}
    if not _public(record):
        return dict(entry, check="not_checked")
    state = _state(page, record["domain"])
    old = record.get("rel")
    prior = [old] if old is not None else []
    if previous:
        prior = [link["rel"] for link in previous["links"]]
    if state == "missing" and prior:
        state = "lost"
    rel = [link["rel"] for link in page["links"]] if state == "live" else []
    return dict(entry, url=record["url"], check=state, rel=rel, previous_rel=prior,
                rel_changed=sorted(rel) != sorted(prior) if rel and prior else None)


def _matches(folder, page, keywords, peer_site):
    if not page.get("replay"):
        return [], None
    root = folder / "checks"
    if not re.fullmatch(r"[0-9]+\.json", page["replay"]):
        raise ValueError("invalid audit replay filename")
    source = project.read(root / page["replay"])["pages"][0]
    if not source.get("html"):
        return [], None
    markup = audit.snapshot(root, source["html"])
    linked = None if not peer_site else any(audit.extract(markup, page["final_url"], peer_site, None, set()))
    parser = mentions.BodyText()
    parser.feed(markup)
    parser.close()
    text = " ".join("".join(parser.chunks).split()).casefold()
    return [word for word in keywords if word.strip() and re.search(
        r"(?<!\w)" + re.escape(word.strip().casefold()) + r"(?!\w)", text)], linked


def analyze(result, history, peer_paths, folder):
    site = result["site"]
    own, shared, profile = _listings(history, peer_paths, site)
    current = result.get("audit") or {"site": site, "pages": []}
    rows = {p["url"]: p for p in current["pages"]}
    old = {}
    if own:
        runs = project.history(history)
        if runs:
            prior = project.read(runs[-1] / "run.json").get("baseline")
            old = compare_snapshots.pages_by_url(prior, site) if prior else {}
    listings = [_listing(r, rows.get(r["url"]), old.get(r["url"])) for r in own.values()]
    blocked = set((result.get("gsc") or {}).get("existing", []))
    for page in rows.values():
        if page["links"] or page.get("alternate_links"):
            blocked.update(prospects.domain(audit.http_host(page[k])) for k in ("url", "final_url") if page.get(k))
    reuse = []
    for domain, (_, url, peer_site) in shared.items():
        if prospects.scope_match(domain, blocked):
            continue
        page = rows.get(url)
        state = _state(page, domain)
        keywords = profile.get("keywords", [])
        matches, linked = ([], None)
        if state == "missing":
            matches, linked = _matches(folder, page, keywords, peer_site)
        fit = "review" if matches and linked else "unconfirmed"
        reuse.append(dict(domain=domain, url=url, check=state, fit=fit,
                          peer_link_observed=linked, matches=matches))
    return dict(project=bool(history), peers=len(peer_paths), listings=listings, reuse=reuse,
                windows=_windows(history, date.fromisoformat(result["checked_at"][:10]), current))


def render(data, language):
    ko = language == "ko"
    def tr(en, kr):
        return kr if ko else en

    lines = ["## " + tr("Directory follow-up and link history", "디렉터리 재확인 및 링크 변화")]
    if not data["project"]:
        return lines + [tr("No project selected. Save a dated audit to compare after 7, 14 and 30 days.",
                           "선택한 프로젝트가 없습니다. 날짜별 검사 결과를 저장하면 7일·14일·30일 경과 후 비교할 수 있습니다.")]
    labels = {"live": ("link confirmed", "링크 확인"), "alternate": ("alternate host only", "별칭 호스트만 확인"),
              "missing": ("no target link observed", "대상 링크 미발견"), "lost": ("prior link missing", "이전 링크 미발견"),
              "gone": ("source gone", "출처 삭제"), "unknown": ("unverified", "확인 불가"),
              "not_checked": ("not checked", "미검사"), "redirected": ("different domain", "다른 도메인으로 이동"),
              "published": ("published", "게재"), "pending": ("pending", "심사 중")}
    for item in data["listings"]:
        line = f"- {item['date']} · {labels[item['status']][ko]} · {labels[item['check']][ko]}"
        if item.get("rel_changed"):
            line += tr(" · rel changed", " · rel 변경")
        if item.get("rel"):
            line += " · rel " + free_report.text(", ".join(" ".join(tokens) or "∅" for tokens in item["rel"]))
        lines.append(line + " · " + free_report.text(item.get("url", item["domain"])))
    if not data["listings"]:
        lines.append(tr("No eligible directory records.", "재확인할 디렉터리 기록이 없습니다."))
    if data["peers"]:
        lines.append("### " + tr("Other projects’ public listings", "다른 프로젝트의 공개 게재 사례"))
        lines.append(tr("Keyword matches warrant review only. Check audience, cost and rules before proceeding.",
                        "키워드 일치는 검토 단서입니다. 대상 독자, 비용 및 등록 조건을 별도로 확인하세요."))
        if not data["reuse"]:
            lines.append(tr("No unsuppressed listings.", "제외 조건을 통과한 게재 사례가 없습니다."))
        for peer in data["reuse"]:
            fit = (tr("review", "검토") + " · " + free_report.text(", ".join(peer["matches"]))
                   if peer["fit"] == "review" else tr("fit unknown", "적합성 미확인"))
            peer_link = {True: tr("peer link seen", "다른 프로젝트 링크 확인"),
                         False: tr("peer link not seen", "다른 프로젝트 링크 미발견"),
                         None: tr("peer link unverified", "다른 프로젝트 링크 미확인")}
            lines.append(f"- {fit} · {peer_link[peer['peer_link_observed']]} · "
                         f"{labels[peer['check']][ko]} · {free_report.text(peer['url'])}")
    lines.append("### " + tr("Same-source comparisons", "동일 출처 비교"))
    for window in data["windows"]:
        line = f"- {window['days']}" + tr(" days", "일")
        if window["status"] == "no_baseline":
            lines.append(line + tr(" · no dated baseline", " · 기준 자료 없음"))
            continue
        line += f" · {window['baseline_date']} ({window['elapsed_days']}" + tr(" days ago)", "일 전)")
        if window["status"] == "no_overlap":
            lines.append(line + tr(" · no comparable observations", " · 비교 가능한 관측 없음"))
            continue
        line += tr(" · matched sources ", " · 비교 출처 ") + str(window["matched"])
        line += tr(" · linked sources ", " · 링크가 있는 출처 ") + f"{window['live_before']} → {window['live_after']}"
        line += tr(" · new/lost/changed pairs ", " · 신규/유실/변경 링크 쌍 ") + "/".join(
            str(len(window[k])) for k in ("new", "lost", "changed"))
        line += tr(" · removed pages ", " · 삭제 페이지 ") + str(len(window["gone"]))
        line += tr(" · unknown/omitted/additional ", " · 미확인/누락/추가 ") + "/".join(
            str(window[k]) for k in ("unavailable", "omitted", "additional"))
        lines.append(line)
    return lines
