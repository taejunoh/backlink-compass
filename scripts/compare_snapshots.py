"""Compare audited source-target pairs and retain the last conclusive evidence."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

if __package__:
    from .audit import host, http_host
else:
    from audit import host, http_host


STATES = ("live", "missing", "lost", "gone", "unknown")


def pages_by_url(snapshot, site):
    if not isinstance(snapshot, dict) or host(snapshot.get("site")) != site:
        raise ValueError("snapshot site mismatch")
    if not isinstance(snapshot.get("pages"), list):
        raise ValueError("expected a pages array")
    pages = {}
    for page in snapshot["pages"]:
        if not isinstance(page, dict):
            raise ValueError("expected a page object")
        url = page.get("url")
        http_host(url)
        state, links = page.get("state"), page.get("links")
        if url in pages or state not in STATES or not isinstance(links, list):
            raise ValueError("invalid or duplicate audited page")
        status = page.get("status")
        if ((state == "live") != bool(links)
                or (state == "gone" and status not in (404, 410))
                or (state in ("live", "missing", "lost") and status != 200)):
            raise ValueError("inconsistent page state, links or status")
        for link in links:
            if (not isinstance(link, dict) or http_host(link.get("href")) != site
                    or not isinstance(link.get("anchor"), str)
                    or not isinstance(link.get("rel"), list)
                    or not all(isinstance(x, str) for x in link["rel"])):
                raise ValueError("invalid link for this site")
        pages[url] = page
    return pages


def by_target(page):
    groups = defaultdict(list)
    for link in page.get("links", []):
        rel = sorted({token.lower() for token in link["rel"]})
        groups[link["href"]].append({"anchor": link["anchor"], "rel": rel})
    for links in groups.values():
        links.sort(key=lambda link: (link["anchor"], link["rel"]))
    return groups


def compare(previous, current):
    """Accept an earlier audit, a comparison result, or None for the first run."""
    if not isinstance(current, dict):
        raise ValueError("expected an audit report")
    site = host(current.get("site"))
    if isinstance(previous, dict):
        previous = previous.get("baseline", previous)
    prior = {} if previous is None else pages_by_url(previous, site)
    observed = pages_by_url(current, site)
    baseline = prior.copy()
    changes = {key: [] for key in ("new", "lost", "changed", "gone", "unknown")}
    changes["omitted"] = sorted(prior.keys() - observed.keys())
    for url, page in sorted(observed.items()):
        if page["state"] == "unknown":
            changes["unknown"].append(url)
            continue
        baseline[url] = page
        if page["state"] == "gone":
            changes["gone"].append(url)
            continue
        before = by_target(prior.get(url, {}))
        after = by_target(page)
        for href in sorted(before.keys() | after.keys()):
            old, new = before.get(href, []), after.get(href, [])
            if old != new:
                key = "changed" if old and new else "new" if new else "lost"
                changes[key].append(dict(url=url, href=href, before=old, after=new))
    pages = [baseline[url] for url in sorted(baseline)]
    counts = Counter(page["state"] for page in pages)
    anchors = Counter(link.get("category", "OTHER") for page in pages for link in page["links"])
    changes["baseline"] = {
        "site": site, "pages": pages,
        "counts": {state: counts[state] for state in STATES},
        "anchors": {k: anchors[k] for k in ("BRAND", "URL", "EXACT", "OTHER")},
    }
    return changes


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("current", type=Path)
    cli.add_argument("--previous", type=Path, help="prior audit or comparison JSON")
    args = cli.parse_args()
    try:
        prior = json.loads(args.previous.read_text(encoding="utf-8")) if args.previous else None
        report = compare(prior, json.loads(args.current.read_text(encoding="utf-8")))
        print(json.dumps(report, indent=2, ensure_ascii=False))
    except (OSError, ValueError, TypeError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
