"""Generate search queries and check third-party pages for unlinked brand mentions."""
import argparse
from datetime import datetime, timezone
import http.client
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urljoin

if __package__:
    from . import audit, prospects, verify_links
else:
    import audit
    import prospects
    import verify_links


class BodyText(HTMLParser):
    """Extract static body text, skipping common non-visible regions."""
    hidden_tags = {"script", "style", "head", "title", "template", "noscript", "textarea", "iframe"}
    void = set("area base br col embed hr img input link meta param source track wbr".split())
    breaks = set("address article aside blockquote br div footer h1 h2 h3 h4 h5 h6 header hr "
                 "li main nav p section table td th tr".split())

    def __init__(self):
        super().__init__()
        self.hidden = []
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.hidden.clear()
        props = dict(attrs)
        style = props.get("style") or ""
        if tag not in self.void and (
            self.hidden or tag in self.hidden_tags or "hidden" in props
            or (props.get("aria-hidden") or "").lower() == "true"
            or re.search(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\b", style, re.I)
        ):
            self.hidden.append(tag)
        elif tag in self.breaks:
            self.chunks.append(" ")

    def handle_endtag(self, tag):
        if self.hidden:
            if self.hidden[-1] == tag:
                self.hidden.pop()
        elif tag in self.breaks:
            self.chunks.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.chunks.append(data)


def terms(config):
    aliases = config.get("aliases", [])
    if not isinstance(aliases, list) or len(aliases) > 20:
        raise ValueError("expected at most 20 aliases")
    names = {}
    for value in [config.get("brand"), *aliases]:
        key = audit.normalized(value)
        if len(value) > 150 or '"' in value:
            raise ValueError("use short brand names without double quotes")
        names.setdefault(key, unicodedata.normalize("NFC", " ".join(value.split())))
    # Generate spacing only from visible casing, never translate or infer an owner.
    for name in list(names.values()):
        spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
        if spaced != name and len(spaced) <= 150 and len(names) < 21:
            names.setdefault(audit.normalized(spaced), spaced)
    return list(names.values())


# Keep the final boundary after a complete particle. Accepting arbitrary
# Hangul there would also match unrelated compounds such as 키트박스.
PARTICLES = (
    "은 는 이 가 을 를 의 에 에서 에게 에게서 한테 와 과 랑 이랑 으로 로 도 만 부터 까지 "
    "보다 처럼 만큼 마다 조차 마저 라고 이라고 라는 이라는 란 이란 입니다 이다 입니다만 "
    "에는 에도 에만 에서만 에서부터 만으로 로만 으로만 "
    "와는 과는 와도 과도 랑은 이랑은 랑도 이랑도 "
    "보다는 보다도 처럼은 처럼도 만큼은 만큼도 "
    "부터는 부터도 까지는 까지도 에게는 에게도 한테는 한테도 "
    "에서는 에서도 에서부터는 에서부터도 "
    "으로는 로는 으로도 로도 만으로는 만으로도"
).split()


def brand_pattern(names):
    """Build literal alternatives, including common singular-to-plural forms."""
    variants = set(names)
    for name in names:
        # Avoid guessing suffixes for short acronyms, numbers and symbols.
        if not re.search(r"[a-zA-Z]{3,}$", name):
            continue
        if re.search(r"[^aeiou\W\d_]y$", name, re.I):
            variants.add(name[:-1] + "ies")
        else:
            variants.add(name + ("es" if name.lower().endswith(("s", "x", "z", "ch", "sh")) else "s"))

    def literal(name):
        # Replace internal separators only. Preserve symbols in names like C++.
        pieces = re.split(r"(?<=\w)(?: +| *[-‐‑] *)(?=\w)", name)
        return r"(?: | ?[-‐‑] ?)".join(map(re.escape, pieces))

    choices = "|".join(literal(x) for x in sorted(variants, key=lambda x: (-len(x), x)))
    # Apostrophes already delimit possessives. Exclude particles from the
    # matched brand string so snippets preserve the original spelling.
    return re.compile(r"(?<!\w)(?:" + choices + r")(?=(?:" + "|".join(PARTICLES) + r")?(?!\w))", re.I)


def classify(markup, url, roots, pattern):
    if (not markup or not re.search(r"</(?:body|html)\s*>", markup, re.I)
            or verify_links.CHALLENGE.search(markup)
            or re.search(r'<meta\b[^>]*http-equiv\s*=\s*["\']?refresh', markup, re.I)):
        return {"state": "unknown", "reason": "incomplete page, redirect or challenge"}
    body = BodyText()
    body.feed(markup)
    body.close()
    text = unicodedata.normalize("NFC", " ".join("".join(body.chunks).split()))
    if text.casefold().rstrip(".…") in {"", "loading", "please wait", "loading page", "loading content"}:
        return {"state": "unknown", "reason": "no static text"}
    match = pattern.search(text)
    if not match:
        return {"state": "absent"}
    parser = audit.Links()
    parser.feed(markup)
    parser.close()
    base = urljoin(url, (parser.base or "").strip())
    links = set()
    for href, _, _ in parser.found:
        try:
            absolute = urljoin(base, href.strip())
            if prospects.scope_match(audit.http_host(absolute), roots):
                links.add(absolute)
        except ValueError:
            continue
    return {"state": "linked" if links else "unlinked", "match": match.group(),
            "snippet": text[max(0, match.start()-90):match.end()+90], "links": sorted(links)}


def scan(manifest: Path, output=None, queries_only=False):
    config = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict):
        raise ValueError("expected a manifest object")
    site = audit.host(config.get("site"))
    roots = {prospects.domain(site), *prospects.domains(config.get("domains", []))}
    names = terms(config)
    exclude = " ".join("-site:" + host for host in sorted(roots))
    results = {"site": site, "queries": [f'"{name}" {exclude}' for name in names],
               "counts": dict.fromkeys(("unlinked", "linked", "absent", "unknown", "own"), 0),
               "pages": []}
    if queries_only:
        return results
    pages = config.get("pages")
    if not isinstance(pages, list) or not 1 <= len(pages) <= 100:
        raise ValueError("expected 1 to 100 pages")
    seen = set()
    for page in pages:
        if not isinstance(page, dict):
            raise ValueError("expected page objects")
        url = page.get("url")
        verify_links.endpoint(url)
        if url in seen:
            raise ValueError("duplicate URL")
        seen.add(url)
        if not output:
            verify_links.endpoint(page.get("final_url", url))
            code = page.get("status")
            if code is not None and (type(code) is not int or not 100 <= code <= 599):
                raise ValueError("invalid HTTP status")
    pattern = brand_pattern(names)
    weak_names = config.get("ambiguous_aliases", [])
    if not isinstance(weak_names, list) or not all(isinstance(v, str) for v in weak_names):
        raise ValueError("expected ambiguous alias list")
    def key(value):
        return re.sub(r"[ ‐‑-]", "", value).casefold()
    ambiguous = {key(v) for v in weak_names}
    weak_names = [n for n in names if key(n) in ambiguous or (n.isascii() and len(n) <= 3)]
    weak_pattern = brand_pattern(weak_names) if weak_names else None
    replay = {"site": site, "domains": sorted(roots), "brand": names[0], "aliases": names[1:],
              "ambiguous_aliases": config.get("ambiguous_aliases", []), "pages": []}
    if output:
        output.mkdir(mode=0o700)
    for index, page in enumerate(pages, 1):
        url = page["url"]
        info = dict(url=url, final_url=url, status=None, redirects=[])
        markup = None
        if output:
            info["checked_at"] = datetime.now(timezone.utc).isoformat()
            if not prospects.scope_match(audit.http_host(url), roots):
                try:
                    markup = verify_links.fetch(url, site, info)
                except (OSError, http.client.HTTPException, ValueError, RecursionError) as exc:
                    info["reason"] = type(exc).__name__
            try:
                verify_links.endpoint(info["final_url"])
            except ValueError:
                info.update(final_url=url, reason="invalid redirect")
            snapshot = {k: info[k] for k in ("url", "final_url", "status")}
            if markup is not None:
                snapshot["html"] = f"{index:03}.html"
                (output / snapshot["html"]).write_text(markup, encoding="utf-8")
            replay["pages"].append(snapshot)
        else:
            info.update(final_url=page.get("final_url", url), status=page.get("status"))
            if info["status"] == 200 and page.get("html"):
                markup = audit.snapshot(manifest.resolve().parent, page["html"])
        row = dict(**info, match=None, snippet=None, links=[], state="unknown")
        if any(prospects.scope_match(audit.http_host(u), roots) for u in (url, info["final_url"])):
            row["state"] = "own"
        elif markup is not None and info["status"] == 200:
            try:
                row.update(classify(markup, info["final_url"], roots, pattern))
                if row["state"] == "unlinked":
                    if weak_pattern and weak_pattern.fullmatch(row["match"]):
                        stronger = [n for n in names if n not in weak_names]
                        better = classify(markup, info["final_url"], roots, brand_pattern(stronger)) if stronger else {}
                        if better.get("match"):
                            row.update(better)
                        else:
                            row["ambiguous"] = True
            except (ValueError, AssertionError, RecursionError):
                row["reason"] = "malformed HTML"
        results["pages"].append(row)
        results["counts"][row["state"]] += 1
    if output:
        verify_links.save(output / "replay.json", replay)
        verify_links.save(output / "report.json", results)
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--queries-only", action="store_true")
    mode.add_argument("--live", action="store_true")
    cli.add_argument("--output", type=Path, help="new directory for live results")
    args = cli.parse_args()
    if args.live != bool(args.output):
        cli.error("use --live and --output together")
    try:
        print(json.dumps(scan(args.manifest, args.output, args.queries_only),
                         indent=2, ensure_ascii=False))
    except (OSError, ValueError, RuntimeError) as exc:
        cli.error(str(exc))
