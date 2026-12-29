"""Build a dated, immutable project snapshot and a seven-day Markdown review."""
import argparse
import csv
from datetime import date, timedelta
from decimal import InvalidOperation
import html
from pathlib import Path
import sqlite3
import tempfile

if __package__:
    from . import (compare_snapshots, free_report, outreach_tracker, project, prospects,
                   score_prospects, treg_import)
else:
    import compare_snapshots
    import free_report
    import outreach_tracker
    import project
    import prospects
    import score_prospects
    import treg_import


def render(run):
    lines = [f"# {run['site']} · {run['start']} to {run['date']}", "",
             "## Prospect research", ""]
    profile = run["profile"]
    if profile.get("use_dr_grid"):
        lines.append(f"Optional Ahrefs DR screen: {project.readiness(profile)}.")
    coverage = run["coverage"]
    if coverage is None:
        lines.append("No prospect sample supplied.")
    else:
        lines += [f"Source: {coverage['source']}. Rival pairs observed: "
                  f"{coverage['pairs_observed']}/{coverage['pairs_expected']}.",
                  f"Candidates: {len(run['candidates'])}. First seen: {len(run['first_seen'])}."]
        if "rows" in coverage:
            lines.append(f"Sample: {coverage['rows']} rows from {coverage['source_hosts']} source hosts.")
        if coverage.get("missing_competitors"):
            lines.append("No observations for: " + ", ".join(coverage["missing_competitors"]))
        for page in coverage["pages"]:
            lines.append(f"- {' + '.join(page['targets'])}: {page['returned']} of {page['total']} "
                         f"rows. Own site excluded by provider: {page['site_excluded_in_request']}.")
        lines.append("Limited samples cannot establish absence. First seen means new to this project.")
    lines.extend(run["free_summary"])
    if run["cost_usd"] is not None:
        lines += ["", f"Imported MCP charges this run: {run['cost_usd']} USD."]
    lines += ["", "## Next publishers", ""]
    picks = [row for row in run["candidates"] if row["eligible"]][:5]
    if not picks:
        lines.append("No reviewed, unsuppressed publishers ready for a draft.")
    for row in picks:
        lines.append(f"- {row['domain']} ({row['score']}/100) · {html.escape(row['source_url'])}"
                     f" · {html.escape(' '.join(row['reader_benefit'].split()))}")
    review = [row for row in run["candidates"] if not row["eligible"] and row["score"] > 0
              and not row.get("suppressed")][:5]
    if review:
        lines += ["", "Research before drafting:"]
        lines.extend(f"- {row['domain']} · {', '.join(row['reasons'])}" for row in review)
    log = run["outreach"]
    lines += ["", "## Outreach in the last seven days", ""]
    lines.append((f"Drafts: {log['drafts']}. Sent: {log['sent']}. Replies: {log['replies']}. "
                  f"Opt-outs: {log['opt_outs']}.") if log["recorded"] else "No outreach log available.")
    lines += ["", "## Link checks since the last observation", ""]
    checks = run["audit"]
    if checks is None:
        lines.append("No new page checks. Prior evidence retained.")
    else:
        pages = checks["pages"]
        lost_sources = {item["url"] for item in run["changes"]["lost"]}
        missing = [p for p in pages if p["state"] == "missing" and p["url"] not in lost_sources]
        flagged_losses = [p for p in pages if p["state"] == "lost" and p["url"] not in lost_sources]
        if flagged_losses:
            lines.append(f"Pages flagged lost by prior_live without a stored target: {len(flagged_losses)}.")
        lines.append(f"Live pages: {sum(p['state']=='live' for p in pages)}/{len(pages)}. "
                     f"Missing without a prior link: {len(missing)}.")
        for key, entries in run["changes"].items():
            label = "First observed" if key == "new" else key.title()
            lines.append(f"- {label}: {len(entries)}")
            for entry in entries:
                detail = entry if isinstance(entry, str) else f"{entry['url']} → {entry['href']}"
                lines.append("  - " + html.escape(detail))
        links = [link for page in pages for link in page["links"]]
        if links:
            lines += ["", "Anchor mix:"]
            for label in ("BRAND", "URL", "EXACT", "OTHER"):
                n = sum(x.get("category", "OTHER") == label for x in links)
                lines.append(f"- {label}: {n} ({n/len(links):.1%})")
            flagged = sum(bool({"nofollow", "sponsored", "ugc"}.intersection(x["rel"])) for x in links)
            lines.append(f"- Qualified anchors (nofollow, sponsored or ugc): {flagged}")
    return "\n".join(lines) + "\n"


def build(root, day, *, gaps=None, mcp=None, exports=None, evidence=None, audit=None,
          gsc=None, recovery=None, mentions=None, sitemap=None):
    if not any((gaps, mcp, exports, audit, gsc, recovery, mentions, sitemap)) and not (root / "outreach.sqlite3").is_file():
        raise ValueError("provide prospect data, an audit or outreach history")
    config = project.validate(project.read(root / "config.json"))
    site = config["site"]
    paths = project.history(root)
    if paths and day.isoformat() <= paths[-1].name:
        raise ValueError("use a date after the latest run; snapshots are immutable")
    last = project.read(paths[-1] / "run.json") if paths else {}
    if last and (last["site"] != site or last["profile"]["competitors"] != config["competitors"]):
        raise ValueError("site or competitor scope changed; initialize a separate project")
    free = free_report.load(config, gsc=gsc, recovery=recovery, mentions=mentions, sitemap=sitemap)
    gsc_hosts = sorted(set(last.get("gsc_hosts", [])) | set(free.get("gsc", {}).get("existing", [])))
    existing = sorted(set(config["existing"] + gsc_hosts))
    rivals = config["competitors"]
    if not rivals and any((gaps, exports, mcp)):
        raise ValueError("competitor research requires a competitor profile")
    if sum(bool(x) for x in (gaps, mcp, exports)) > 1:
        raise ValueError("choose one prospect source")
    result = None
    if mcp:
        result = treg_import.load_calls({**config, "existing": existing}, mcp)
    elif exports:
        result = score_prospects.from_csv(site, rivals, existing, exports)
    elif gaps:
        payload = project.read(gaps)
        if (prospects.domain(payload["site"]) != prospects.domain(site)
                or sorted(prospects.domains(payload["competitors"])) != rivals):
            raise ValueError("gap scope mismatch")
        payload["existing"] = prospects.domains(payload.get("existing", [])) + existing
        result = prospects.merge(payload)
        result["coverage"]["source"] = "saved domain intersection"
    if evidence and result is None:
        raise ValueError("review evidence requires a current prospect sample")
    paid = result.get("charges", {}) if result else {}
    ledger = last.get("ledger", {})
    if ledger.keys() & paid.keys():
        raise ValueError("MCP receipt already accounted for")
    reviews = project.read(evidence) if evidence else {}
    ranked = score_prospects.score(result, reviews) if result else []
    checks = project.read(audit) if audit else None
    baseline = last.get("baseline")
    changes = {}
    if checks is not None:
        if checks["site"] != site:
            raise ValueError("audit site mismatch")
        changes = compare_snapshots.compare(baseline, checks)
        baseline = changes.pop("baseline")
        free_report.compare_pairs(free, checks)
    linked = {score_prospects.url_host(p[key]) for p in (baseline or {}).get("pages", [])
              if p["state"] == "live" for key in ("url", "final_url") if p.get(key)}
    linked.update(score_prospects.url_host(item[key])
                  for item in free.get("mentions", {}).get("pages", []) if item["state"] == "linked"
                  for key in ("url", "final_url"))
    blocked = outreach_tracker.blocked(root)
    summary = free_report.summarize(free, blocked | linked | set(existing))
    review_by_host = {prospects.domain(k): v for k, v in reviews.items()}
    for row in ranked:
        if config.get("use_dr_grid"):
            reviewer = review_by_host.get(row["domain"], {})
            own, other = project.readiness(config), project.readiness(reviewer)
            if "unmeasured" in (own, other) or "build resources" in (own, other) or (
                    reviewer["ahrefs_dr"] > 3 * config["ahrefs_dr"]):
                row["eligible"] = False
                row["reasons"].append("hold under optional Ahrefs DR screen")
            else:
                row["format"] = "citation" if "citation" in (own, other) else "contribution"
        contacted = prospects.scope_match(row["domain"], blocked)
        has_link = prospects.scope_match(row["domain"], linked)
        row["suppressed"] = contacted or has_link
        if contacted:
            row["reasons"].append("prior outreach or opt-out")
        if has_link:
            row["reasons"].append("already linked in the latest conclusive audit")
        if row["suppressed"]:
            row["eligible"] = False
    known = set(last.get("known", []))
    seen = {row["domain"] for row in ranked}
    start = (day - timedelta(days=6)).isoformat()
    run = dict(site=site, profile=config, date=day.isoformat(), start=start,
               free=free, free_summary=summary, gsc_hosts=gsc_hosts,
               previous=last.get("date"), known=sorted(known | seen), first_seen=sorted(seen-known),
               candidates=ranked, coverage=result["coverage"] if result else None,
               evidence=reviews, audit=checks, baseline=baseline, changes=changes,
               charges=paid, ledger={**ledger, **paid}, cost_usd=result.get("cost_usd") if result else None,
               outreach=outreach_tracker.summary(root, start, day.isoformat()))
    folder = root / "runs"
    dest = folder / day.isoformat()
    if dest.exists():
        raise ValueError("destination already exists")
    with tempfile.TemporaryDirectory(dir=folder, prefix=".pending-") as work:
        stage = Path(work)
        project.save(stage / "run.json", run)
        (stage / "report.md").write_text(render(run), encoding="utf-8")
        stage.rename(dest)
    return dest


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--date", type=date.fromisoformat, default=date.today())
    src = cli.add_mutually_exclusive_group()
    src.add_argument("--gaps", type=Path)
    src.add_argument("--mcp", nargs="+", type=Path)
    src.add_argument("--csv", nargs="+", type=Path)
    cli.add_argument("--evidence", type=Path)
    cli.add_argument("--audit", type=Path)
    for flag in ("gsc", "recovery", "mentions", "sitemap"):
        cli.add_argument("--" + flag, type=Path, help="JSON report from the corresponding free tool")
    args = cli.parse_args()
    try:
        dest = build(args.root, args.date, gaps=args.gaps, mcp=args.mcp, exports=args.csv,
                     evidence=args.evidence, audit=args.audit, gsc=args.gsc,
                     recovery=args.recovery, mentions=args.mentions, sitemap=args.sitemap)
        print(dest / "report.md")
    except (ValueError, OSError, TypeError, KeyError, AttributeError, IndexError, csv.Error,
            sqlite3.Error, InvalidOperation) as exc:
        cli.error(str(exc))
