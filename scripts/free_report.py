"""Validate free research outputs and summarize them for the project history."""
from collections import Counter
from html import escape

if __package__:
    from . import audit, project, prospects, reclaim
else:
    import audit
    import project
    import prospects
    import reclaim


def load(config, *, gsc=None, recovery=None, mentions=None, sitemap=None):
    site = config["site"]
    data = {}
    for key, path in (("gsc", gsc), ("recovery", recovery), ("mentions", mentions)):
        if path:
            item = project.read(path)
            if item["site"] != site:
                raise ValueError(f"{key} site mismatch")
            data[key] = item
    if gsc:
        item = data["gsc"]
        item["existing"] = prospects.domains(item["existing"])
        if any(audit.http_host(url) != site for url in item["targets"]):
            raise ValueError("GSC target host mismatch")
        for url in item["sources"]:
            audit.http_host(url)
    if recovery:
        for row in data["recovery"]["destinations"]:
            if prospects.domain(audit.http_host(row["url"])) != prospects.domain(site):
                raise ValueError("destination host mismatch")
    if mentions:
        for row in data["mentions"]["pages"]:
            audit.http_host(row["url"])
            audit.http_host(row["final_url"])
            if row["state"] not in ("linked", "unlinked", "unknown", "absent", "own"):
                raise ValueError("unknown mention state")
    if sitemap:
        report = project.read(sitemap)
        own, rival = report["own"], report["competitor"]
        if own and (own["host"] or own["url_count"]) and own["host"] != site:
            raise ValueError("own sitemap site mismatch")
        if (rival["host"] or rival["url_count"]) and not prospects.scope_match(
                prospects.domain(rival["host"]), config["competitors"]):
            raise ValueError("sitemap host outside the competitor list")
        data["sitemap"] = report
    return data


def compare_pairs(data, checks):
    """Reconcile independently supplied files without replacing HTTP observations."""
    if "gsc" not in data or checks is None:
        return
    evidence, pairs = reclaim.reconcile(data["gsc"], checks)
    data["pair_checks"] = pairs
    if "recovery" in data:
        report = data["recovery"]
        report["pair_checks"] = pairs
        for row in report["destinations"]:
            if row["url"] in evidence:
                row.update(evidence[row["url"]])
        report["destinations"].sort(key=reclaim.priority)


def text(value):
    """Keep evidence as plain text, including Markdown image syntax."""
    value = escape(" ".join(value.split()))
    return "".join("\\" + c if c in r"\[]*_`" else c for c in value)


def summarize(data, blocked):
    if not data:
        return []
    lines = ["", "## Free research", ""]
    if "gsc" in data:
        item = data["gsc"]
        lines.append(f"- Search Console format · Sources: {len(item['sources'])}. "
                     f"Destinations: {len(item['targets'])}. Known pairs: {len(item['links'])}. "
                     f"Sources without a known target: {item['coverage']['unpaired_sources']}.")
    pairs = data.get("pair_checks", data.get("recovery", {}).get("pair_checks", []))
    if pairs:
        counts = Counter(pair["state"] for pair in pairs)
        lines.append(f"- Search Console pairs: {counts['confirmed']} confirmed, {counts['changed']} changed, "
                     f"{counts['missing']} missing, {counts['unknown']} unknown.")
        for pair in [p for p in pairs if p["state"] in ("changed", "missing")][:10]:
            now = ", ".join(text(url) for url in pair["current_targets"][:3]) or "no current link"
            lines.append(f"  - {text(pair['source_url'])} · Previously {text(pair['target_url'])} · Now {now}")
    if "recovery" in data:
        rows = data["recovery"]["destinations"]
        counts = Counter(r["state"] for r in rows)
        lines.append(f"- Destinations: {counts['broken']} broken, {counts['redirected']} redirected, "
                     f"{counts['external_redirect']} changed host, {counts['reachable']} reachable, "
                     f"{counts['unknown']} unknown.")
        for row in [r for r in rows if r["state"] == "broken"][:10]:
            lines.append(f"  - HTTP {row['status']} · {text(row['url'])} · "
                         f"Known referring pages: {len(row['sources'])}. "
                         f"Verified now: {len(row.get('confirmed_sources', []))}. Review restoration.")
            if row.get("incoming_links") is not None:
                lines.append(f"    - Search Console incoming links (historical): {row['incoming_links']}")
            lines.extend(f"    - Source: {text(url)}" for url in row["sources"][:3])
    if "mentions" in data:
        rows = data["mentions"]["pages"]
        counts = Counter(r["state"] for r in rows)
        lines.append(f"- Brand mentions: {counts['unlinked']} unlinked, {counts['linked']} linked, "
                     f"{counts['unknown']} unknown. Review before drafting.")
        seen = set()
        for row in rows:
            url = row["final_url"]
            host = prospects.domain(audit.http_host(url))
            if row["state"] != "unlinked" or host in seen or any(
                    prospects.scope_match(prospects.domain(audit.http_host(u)), blocked)
                    for u in (url, row["url"])):
                continue
            seen.add(host)
            lines.append(f"  - Review {text(url)}")
            if len(seen) == 5:
                break
    if "sitemap" in data:
        report = data["sitemap"]
        rival = report["competitor"]
        partial = any(item and item["partial"] for item in (rival, report["own"]))
        lines.append(f"- Sitemap: {rival['host'] or 'unidentified host'} · {rival['url_count']} URLs"
                     + (" (partial)." if partial else "."))
        if report["own"] and not (rival["url_count"] and report["own"]["url_count"]):
            lines.append("  - Comparison unavailable because at least one inventory is empty.")
        elif report["own"]:
            paths = report["competitor_only_paths"]
            lines.append(f"  - Paths only in the competitor sample: {len(paths)}.")
            lines.extend("  - " + text(path) for path in paths[:5])
            for idea in report.get("ideas", [])[:5]:
                lines.append(f"  - Resource hypothesis · {text(idea['title'])} · "
                             f"Effort {text(idea['effort'])} · {text(idea['value'])} · "
                             f"Evidence {text(idea['source_url'])}")
    return lines
