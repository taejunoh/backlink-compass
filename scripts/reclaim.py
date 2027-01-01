"""Check the destination of incoming links. Never change redirects or content."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import http.client
import json
from pathlib import Path
from urllib.parse import quote, urldefrag, urljoin, urlsplit

if __package__:
    from . import audit, project, landing, verify_links as web
else:
    import audit
    import landing
    import project
    import verify_links as web

ACTIONS = {
    "broken": "Check the original intent. Restore the resource or review a relevant permanent replacement.",
    "redirected": "Verify the final content and request a direct link if appropriate.",
    "external_redirect": "Review the change of host before following it.",
    "reachable": "No HTTP repair indicated. Check relevance and possible soft 404s separately.",
    "unknown": "Recheck manually before proposing a repair.",
}


def destination_key(url):
    """HTTP sends / for an empty path. Keep other trailing slashes distinct."""
    parts = urlsplit(url)
    return parts._replace(path=parts.path or "/", fragment="").geturl()


def reconcile(report, audit_report=None):
    """Keep historical GSC evidence separate from links seen in the current audit."""
    site = audit.host(report["site"])
    checks = audit_report if audit_report is not None else report
    if audit.host(checks["site"]) != site:
        raise ValueError("audit site mismatch")
    targets = {}

    def target(url):
        if audit.http_host(url) != site:
            raise ValueError("destination must match the exact site hostname")
        key = destination_key(url)
        return targets.setdefault(key, dict(sources=set(), confirmed_sources=set(), incoming_links=None))

    for url in report.get("targets", []):
        target(url)
    for url, count in report.get("incoming_links", {}).items():
        if type(count) is not int or count < 0:
            raise ValueError("invalid incoming link count")
        row = target(url)
        row["incoming_links"] = max(count, row["incoming_links"] or 0)
    observed = {}
    for page in checks.get("pages", []):
        source = page["url"]
        audit.http_host(source)
        if source in observed:
            raise ValueError("duplicate audited page")
        if page.get("state") == "unknown" or ("state" not in page and not page.get("links")):
            continue
        current = observed[source] = set()
        for link in page.get("links", []):
            row = target(link["href"])
            row["confirmed_sources"].add(source)
            row["sources"].add(source)
            current.add(destination_key(link["href"]))
    pairs = []
    for pair in report.get("links", []):
        source, url = pair["source_url"], pair["target_url"]
        audit.http_host(source)
        row = target(url)
        current = observed.get(source)
        if current is None:
            state = "unknown"
            row["sources"].add(source)
        elif destination_key(url) in current:
            state = "confirmed"
        else:
            state = "changed" if current else "missing"
        pairs.append(dict(**pair, state=state, current_targets=sorted(current or ())))
    for row in targets.values():
        for key in ("sources", "confirmed_sources"):
            row[key] = sorted(row[key])
    return targets, pairs


def priority(row):
    """Use a historical count as an estimate, never add it to known sources."""
    return (row["state"] != "broken", -max(row.get("incoming_links") or 0, len(row["sources"])),
            -len(row.get("confirmed_sources", [])), row["url"])


def probe(url, site):
    """Inspect status and bounded initial HTML without following cross-host redirects."""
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
                        result["initial"] = landing.inspect(response, url)
                        result["state"] = "redirected" if hop else "reachable"
                    break
            finally:
                conn.close()
    except (OSError, http.client.HTTPException, ValueError) as exc:
        result["reason"] = str(exc) if type(exc) is ValueError else type(exc).__name__
    return result


def check(report, *, live=False, statuses=None, audit_report=None, probe_urls=None):
    site = audit.host(report["site"])
    targets, pairs = reconcile(report, audit_report)
    if probe_urls is not None:
        selected = {destination_key(url) for url in probe_urls}
        if not selected.issubset(targets):
            raise ValueError("probe selection must be drawn from known destinations")
        targets = {url: targets[url] for url in sorted(selected)}
    elif not targets:
        raise ValueError("no known destinations; verify the source pages or supply a target export")
    if live and (statuses is not None or len(targets) > 100):
        raise ValueError("live mode takes at most 100 targets and no offline observations")
    if not live and not isinstance(statuses, dict):
        raise ValueError("supply a JSON map of URL to HTTP status for offline checks")
    # Preflight all selected URLs before the first connection. Excluded ports stay offline.
    for url in targets:
        web.endpoint(url)
    items = []
    for url, evidence in targets.items():
        if live:
            row = probe(url, site)
        else:
            status = statuses.get(url)
            if status is not None and (type(status) is not int or not 100 <= status <= 599):
                raise ValueError("invalid HTTP status")
            state = "broken" if status in (404, 410) else "reachable" if status == 200 else "unknown"
            row = dict(url=url, status=status, state=state, final_url=url, redirects=[])
        items.append({**row, **evidence, "action": ACTIONS[row["state"]]})
    items.sort(key=priority)
    counts = Counter(r["state"] for r in items)
    return {"site": site, "mode": "live" if live else "offline",
            "counts": {k: counts[k] for k in ACTIONS}, "destinations": items, "pair_checks": pairs}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path, help="GSC import, source audit, or site + targets JSON")
    cli.add_argument("--audit", type=Path, help="current source audit to compare with GSC pairs")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--statuses", type=Path)
    args = cli.parse_args()
    try:
        data = check(project.read(args.input), live=args.live,
                     audit_report=project.read(args.audit) if args.audit else None,
                     statuses=project.read(args.statuses) if args.statuses else None)
        print(json.dumps(data, indent=2, ensure_ascii=False))
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        cli.error(str(exc))
