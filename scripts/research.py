"""Run all free checks using the public search results collected by Codex."""
import argparse
import csv
from datetime import datetime, timezone
from itertools import zip_longest
from pathlib import Path
import re
import tempfile
from urllib.parse import unquote, urlsplit

if __package__:
    from . import (audit, compare_snapshots, free_report, gsc, ideas, mentions, outreach_tracker, project,
                   prospects, reclaim, sitemaps, verify_links)
else:
    import audit
    import compare_snapshots
    import free_report
    import gsc
    import ideas
    import mentions
    import outreach_tracker
    import project
    import prospects
    import reclaim
    import sitemaps
    import verify_links

LIMIT = 20
ACTION = re.compile(r"(?:^|[/._-])(logout|log-out|signout|sign-out|unsubscribe|delete|reset|"
                    r"confirm|token|activate|checkout|remove|admin|account)(?:$|[/._-])", re.I)


def public_page(url):
    """Conservative automatic sample. Leave parameterized and action URLs for review."""
    try:
        verify_links.endpoint(url)
        parts = urlsplit(url)
        return not parts.query and not ACTION.search(unquote(parts.path))
    except ValueError:
        return False


def inventory(host, notes):
    base = f"https://{host}/"
    locations = []
    try:
        body = sitemaps.fetch(base + "robots.txt", host).decode("utf-8-sig")
        for loc in re.findall(r"(?im)^\s*sitemap\s*:\s*([^\s#]+)", body):
            if public_page(loc) and verify_links.endpoint(loc)[0] == host:
                locations.append(loc)
    except sitemaps.ERRORS:
        notes.append(f"{host} · robots.txt unavailable")
    locations = list(dict.fromkeys(locations))
    for loc in dict.fromkeys(locations[:2] + [base + "sitemap.xml"]):
        try:
            result = sitemaps.inventory(loc, live=True)
            if result["url_count"]:
                if len(locations) > 1 or (locations and loc != locations[0]):
                    result["partial"] = True
                return result
        except sitemaps.ERRORS:
            continue
    notes.append(f"{host} · no usable sitemap")
    return None


def scan_sources(folder, config, urls):
    manifest = folder / "sources.json"
    project.save(manifest, {**config, "pages": [{"url": url} for url in urls]})
    cache = folder / "checks"
    checks = verify_links.verify(manifest, cache)
    pages = []
    for row in checks["pages"]:
        observation = project.read(cache / row["replay"])["pages"][0]
        pages.append({**observation, "url": row["url"], "final_url": observation["url"]})
    replay = cache / "mentions.json"
    project.save(replay, {**config, "pages": pages})
    return checks, mentions.scan(replay)


def destinations(imported, checks, notes):
    """Bound live requests, preserving the full original evidence separately."""
    counts = {}
    for raw, count in imported.get("incoming_links", {}).items():
        key = reclaim.destination_key(raw)
        counts[key] = max(count, counts.get(key, 0))
    urls = list(imported.get("targets", []))
    pages = (checks or {}).get("pages", [])
    urls.extend(link["href"] for row in pages for link in row["links"])
    unique = set(reclaim.destination_key(u) for u in urls)
    eligible = sorted((u for u in unique if public_page(u)),
                      key=lambda u: (-counts.get(u, 0), u))[:LIMIT]
    if len(eligible) < len(unique):
        notes.append(f"destinations excluded or over cap · {len(unique) - len(eligible)}")
    if not unique:
        return None
    return reclaim.check(imported, live=True, audit_report=checks, probe_urls=eligible)


def opportunities(discovery, resources, reports, own, language):
    """Prefer briefs based on reviewed pages over guesses from a URL slug."""
    selected = []
    fields = ("source_url", "title", "input", "output", "value", "effort", "test")
    for brief in discovery.get("briefs", []):
        if not isinstance(brief, dict) or brief.get("source_url") not in resources:
            continue
        if not all(isinstance(brief.get(k), str) and brief[k].strip() for k in fields):
            continue
        selected.append({k: brief[k] for k in fields} |
                        {"priority": len(selected) + 1, "basis": "page"})
    if selected:
        return selected[:10]
    # Do not let thousands of unrelated URLs on a multi-topic site outrank
    # the specific resources selected during search.
    candidates = resources or [url for report in reports for url in report["competitor"]["urls"]]
    return [dict(item, basis="path") for item in ideas.suggest(
        candidates, own["urls"] if own else [], language)]


def run(site, discovery, folder, exports=(), language="en", history=None):
    site = audit.host(site)
    root = prospects.domain(site)
    rivals = list(dict.fromkeys(audit.host(h) for h in discovery.get("competitors", [])))[:3]
    project.validate({"site": site, "competitors": rivals})
    config = dict(site=site, brand=discovery.get("brand") or root.split(".")[0],
                  aliases=discovery.get("aliases", []))
    mentions.terms(config)
    notes, known, previous = [], set(), []
    baseline = None
    if history:
        profile = project.validate(project.read(history / "config.json"))
        if profile["site"] != site:
            raise ValueError("project site mismatch")
        known.update(profile["existing"])
        known.update(outreach_tracker.blocked(history))
        runs = project.history(history)
        if runs:
            last = project.read(runs[-1] / "run.json")
            known.update(last.get("gsc_hosts", []))
            baseline = last.get("baseline")
            for row in (baseline or {}).get("pages", []):
                previous.append(row["url"])
                if row["state"] == "live":
                    known.add(prospects.domain(audit.http_host(row["url"])))
    folder = folder.resolve()
    if folder.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("choose a private output outside the skill")
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    result = dict(**config, language=language, checked_at=datetime.now(timezone.utc).isoformat(),
                  notes=notes, gsc=None, audit=None, recovery=None, mentions=None,
                  competitors=rivals, sitemaps=[], ideas=[], opportunities=[])
    if exports:
        valid = []
        for path in exports:
            try:
                gsc.load(site, [path])
                valid.append(path)
            except (OSError, ValueError, csv.Error):
                notes.append(f"CSV excluded · {path.name}")
        if valid:
            result["gsc"] = gsc.load(site, valid)
    imported = result["gsc"] or {"site": site}
    known.update(imported.get("existing", []))
    groups = [discovery.get("sources", []), previous, imported.get("sources", [])]
    candidates = list(dict.fromkeys(u for batch in zip_longest(*groups) for u in batch if u))
    urls = [u for u in candidates if public_page(u) and not prospects.scope_match(
        audit.http_host(u), [root])][:LIMIT]
    if len(urls) < len(candidates):
        notes.append(f"sources excluded or over cap · {len(candidates)-len(urls)}")
    if urls:
        checks, found = scan_sources(folder, config, urls)
        result.update(audit=checks, mentions=found)
        if baseline:
            result["changes"] = compare_snapshots.compare(baseline, checks)
        for row in checks["pages"]:
            if row["state"] == "live":
                known.update(prospects.domain(audit.http_host(row[key])) for key in ("url", "final_url"))
        for row in found["pages"]:
            if row["state"] == "linked":
                known.update(prospects.domain(audit.http_host(row[key])) for key in ("url", "final_url"))
        for row in found["pages"]:
            hosts = [prospects.domain(audit.http_host(row[k])) for k in ("url", "final_url")]
            if row["state"] == "unlinked" and not any(prospects.scope_match(h, known) for h in hosts):
                result["opportunities"].append(row["final_url"])
                known.update(hosts)
    result["recovery"] = destinations(imported, result["audit"], notes)
    own = inventory(site, notes)
    result["own"] = own
    for rival in rivals:
        other = inventory(rival, notes)
        if other:
            report = sitemaps.compare(other, own, language=language)
            result["sitemaps"].append(report)
    pages = [url for url in discovery.get("resources", []) if public_page(url)
             and audit.http_host(url) in rivals]
    result["resources"] = pages
    result["ideas"] = opportunities(discovery, pages, result["sitemaps"], own, language)
    project.save(folder / "research.json", result)
    (folder / "report.md").write_text(render(result), encoding="utf-8")
    return result


def render(data):
    def tr(en, ko):
        return ko if data["language"] == "ko" else en

    safe = free_report.text
    lines = [f"# {data['site']} · {data['checked_at']}",
             tr("Public sample · No paid API used", "공개 표본 조사 · 유료 API 사용 없음")]
    imported = data["gsc"]
    lines.append("- Search Console · " + (f"{imported['rows']} " + tr("rows", "행") if imported
                 else tr("Skipped, no usable CSV", "사용 가능한 CSV가 없어 생략")))
    checks = data["audit"]
    lines.append("## " + tr("Backlinks", "백링크"))
    if checks:
        for row in checks["pages"]:
            lines.append(f"- {row['state']} · {safe(row['url'])}")
            lines.extend(f"  - → {safe(link['href'])}" for link in row["links"][:5])
    else:
        lines.append(tr("No public sources to verify", "검증할 공개 출처 없음"))
    if data.get("changes"):
        for lost in data["changes"]["lost"]:
            lines.append("- " + tr("Lost link ", "유실 링크 ") + safe(lost["url"]) +
                         " → " + safe(lost["href"]))
    lines.append("## " + tr("Destination recovery", "도착지 복구"))
    recovery = data["recovery"]
    if recovery and recovery["destinations"]:
        for row in recovery["destinations"]:
            lines.append(f"- {row['state']} · HTTP {row['status'] or '?'} · {safe(row['url'])} · "
                         + tr("Confirmed sources ", "현재 확인한 출처 ") + str(len(row["confirmed_sources"]))
                         + (" · GSC " + str(row["incoming_links"]) if row["incoming_links"] is not None else ""))
            if row["state"] == "broken":
                lines.append("  - " + tr("Review restoration or a relevant replacement",
                                         "원문 복원 또는 관련 대체 페이지 검토"))
    else:
        lines.append(tr("No eligible destinations", "확인 가능한 도착지 없음"))
    for pair in (recovery or {}).get("pair_checks", [])[:30]:
        lines.append(f"- GSC {pair['state']} · {safe(pair['source_url'])} → {safe(pair['target_url'])}"
                     + " · " + ", ".join(safe(u) for u in pair["current_targets"][:3]))
    lines.append("## " + tr("Brand mentions", "브랜드 언급"))
    if data["mentions"]:
        counts = data["mentions"]["counts"]
        lines.append(tr("Unlinked / Linked / Unknown", "무링크 / 링크 있음 / 확인 불가")
                     + f" · {counts['unlinked']} / {counts['linked']} / {counts['unknown']}")
        for url in data["opportunities"]:
            lines.append("- " + tr("Review ", "검토 대상 ") + safe(url))
    else:
        lines.append(tr("No candidate pages", "후보 페이지 없음"))
    lines.append("## " + tr("Sitemap samples", "사이트맵 표본"))
    if data["own"]:
        lines.append(f"- {data['site']} · {data['own']['url_count']} URLs"
                     + (" · partial" if data["own"]["partial"] else ""))
    if not data["sitemaps"]:
        lines.append(tr("No usable competitor inventory", "비교 가능한 경쟁사 사이트맵 없음"))
    for report in data["sitemaps"]:
        other = report["competitor"]
        lines.append(f"- {other['host']} · {other['url_count']} URLs · {report['comparison']}")
        if report["comparison"] in ("partial", "sample"):
            lines.append("  - " + tr("Rival-only sample paths ", "경쟁사 표본에만 있는 경로 ")
                         + str(len(report["competitor_only_paths"])))
            lines.extend("  - " + safe(path) for path in report["competitor_only_paths"][:5])
    lines.append("## " + tr("Resource ideas to validate", "검증이 필요한 무료 도구 및 콘텐츠 아이디어"))
    if not data["ideas"]:
        lines.append(tr("Insufficient URL evidence", "판단할 URL 근거 부족"))
    if data["ideas"] and data["ideas"][0]["basis"] == "path":
        lines.append(tr("Based on URL labels only. Verify the pages first.",
                        "URL 표기만으로 추정한 후보입니다. 페이지 내용을 먼저 확인하세요."))
    for idea in data["ideas"]:
        lines.append(f"{idea['priority']}. {safe(idea['title'])} · {safe(idea['effort'])}")
        lines.append(f"   - {safe(idea['input'])} → {safe(idea['output'])}")
        lines.extend("   - " + safe(idea[key]) for key in ("value", "test", "source_url"))
    if data["notes"]:
        lines.append("## " + tr("Coverage limits", "조사 범위 제한"))
        lines.extend("- " + safe(note) for note in data["notes"])
    return "\n\n".join(lines) + "\n"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("site")
    cli.add_argument("--live", action="store_true", required=True)
    cli.add_argument("--discovery", type=Path, required=True)
    cli.add_argument("--gsc", type=Path, action="append", default=[])
    cli.add_argument("--language", choices=["en", "ko"], default="en")
    cli.add_argument("--project", type=Path)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    try:
        folder = args.output or Path(tempfile.mkdtemp(prefix="compass-")) / "results"
        run(args.site, project.read(args.discovery), folder, args.gsc, args.language, args.project)
        print(folder / "report.md")
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
