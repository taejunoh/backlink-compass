"""Check the destination of incoming links. Never change redirects or content."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import http.client
import json
from pathlib import Path
from urllib.parse import quote, urldefrag, urljoin, urlsplit

if __package__:
    from . import audit, project, verify_links as web
else:
    import audit
    import project
    import verify_links as web

ACTIONS = {
    "broken": "Check the original intent. Restore the resource or review a relevant permanent replacement.",
    "redirected": "Verify the final content and request a direct link if appropriate.",
    "external_redirect": "Review the change of host before following it.",
    "reachable": "No HTTP repair indicated. Check relevance and possible soft 404s separately.",
    "unknown": "Recheck manually before proposing a repair.",
}


def collect(report):
    """Keep exact host boundaries and provider evidence. HTTP requests omit fragments."""
    site = audit.host(report["site"])
    targets = {}

    def add(url, source=None):
        if web.endpoint(url)[0] != site:
            raise ValueError("destination must match the exact site hostname")
        refs = targets.setdefault(urldefrag(url).url, set())
        if source is not None:
            web.endpoint(source)
            refs.add(source)

    for url in report.get("targets", []):
        add(url)
    for pair in report.get("links", []):
        add(pair["target_url"], pair["source_url"])
    for page in report.get("pages", []):
        for link in page.get("links", []):
            add(link["href"], page["url"])
    if not targets:
        raise ValueError("no known destinations; verify the source pages or supply a target export")
    return site, targets


def probe(url, site):
    """Inspect status only, with no cross-host requests or response-body downloads."""
    result = dict(url=url, checked_at=datetime.now(timezone.utc).isoformat(),
                  status=None, redirects=[], state="unknown")
    seen = set()
    try:
        for hop in range(web.MAX_REDIRECTS + 1):
            name, port = web.endpoint(url)
            if name != site:
                result.update(state="external_redirect", location=url)
                break
            result.update(final_url=url, status=None)
            if url in seen:
                raise ValueError("redirect loop")
            seen.add(url)
            parts = urlsplit(url)
            path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
            if parts.query:
                path += "?" + quote(parts.query, safe="?/%:@!$&'()*+,;=-._~")
            conn = web.connection(name, port)
            try:
                conn.request("GET", path, headers={"User-Agent": "BacklinkCompass/1.0"})
                with conn.getresponse() as response:
                    result["status"] = status = response.status
                    if response.getheader("cf-mitigated") == "challenge":
                        raise ValueError("challenge")
                    if status in web.REDIRECTS:
                        location = response.getheader("Location")
                        if not location or hop == web.MAX_REDIRECTS:
                            raise ValueError("unresolved redirect")
                        dest = urldefrag(urljoin(url, location)).url
                        if port == 443 and urlsplit(dest).scheme != "https":
                            raise ValueError("HTTPS downgrade")
                        result["redirects"].append({"url": url, "status": status})
                        url = dest
                        continue
                    if status in (404, 410):
                        result["state"] = "broken"
                    elif status == 200:
                        result["state"] = "redirected" if hop else "reachable"
                    break
            finally:
                conn.close()
    except (OSError, http.client.HTTPException, ValueError) as exc:
        result["reason"] = str(exc) if type(exc) is ValueError else type(exc).__name__
    return result


def check(report, *, live=False, statuses=None):
    site, targets = collect(report)
    if live and (statuses is not None or len(targets) > 100):
        raise ValueError("live mode takes at most 100 targets and no offline observations")
    if not live and not isinstance(statuses, dict):
        raise ValueError("supply a JSON map of URL to HTTP status for offline checks")
    items = []
    for url, sources in targets.items():
        if live:
            row = probe(url, site)
        else:
            status = statuses.get(url)
            if status is not None and (type(status) is not int or not 100 <= status <= 599):
                raise ValueError("invalid HTTP status")
            state = "broken" if status in (404, 410) else "reachable" if status == 200 else "unknown"
            row = dict(url=url, status=status, state=state, final_url=url, redirects=[])
        items.append({**row, "sources": sorted(sources), "action": ACTIONS[row["state"]]})
    items.sort(key=lambda r: (r["state"] != "broken", -len(r["sources"]), r["url"]))
    counts = Counter(r["state"] for r in items)
    return {"site": site, "mode": "live" if live else "offline",
            "counts": {k: counts[k] for k in ACTIONS}, "destinations": items}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path, help="GSC import, source audit, or site + targets JSON")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--statuses", type=Path)
    args = cli.parse_args()
    try:
        data = check(project.read(args.input), live=args.live,
                     statuses=project.read(args.statuses) if args.statuses else None)
        print(json.dumps(data, indent=2, ensure_ascii=False))
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        cli.error(str(exc))
