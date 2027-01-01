"""Run all free checks using the public search results collected by the active host."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from itertools import zip_longest
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.parse import unquote, urlsplit

if __name__ == "__main__" and sys.version_info < (3, 10):
    raise SystemExit("Backlink Compass requires Python 3.10+. Select a newer interpreter before running research.")

if __package__:
    from . import followup, opportunity_evidence, landing
    from .research_checks import check_markdown, fingerprint, stage, summary, validate
    from . import (audit, compare_snapshots, free_report, gsc, ideas, mentions, outreach_tracker, project,
                   prospects, reclaim, sitemaps, verify_links)
else:
    import followup
    import opportunity_evidence
    import landing
    from research_checks import check_markdown, fingerprint, stage, summary, validate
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


def inventory(host, notes, robots=None):
    base = f"https://{host}/"
    locations = []
    try:
        body = sitemaps.fetch(base + "robots.txt", host).decode("utf-8-sig")
        if robots is not None:
            robots[host] = body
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


def alternate(site):
    return site[4:] if site.startswith("www.") else "www." + site


def competitors(site, candidates, notes, stats):
    """Keep the first usable host per non-overlapping scope, then apply the cap."""
    roots = [prospects.domain(site)]
    rivals = []
    for value in candidates:
        try:
            host = audit.host(value)
            root = prospects.domain(host)
        except ValueError:
            stats["excluded"] += 1
            notes.append("competitor excluded · ?")
            continue
        overlap = any(prospects.scope_match(root, [r]) or prospects.scope_match(r, [root]) for r in roots)
        if overlap or len(rivals) == 3:
            stats["duplicates" if overlap else "over_limit"] += 1
            notes.append(f"competitor excluded · {host}")
            continue
        roots.append(root)
        rivals.append(host)
    return rivals


def scan_sources(folder, config, urls):
    manifest = folder / "sources.json"
    project.save(manifest, {**config, "pages": [{"url": url} for url in urls]})
    cache = folder / "checks"
    checks = verify_links.verify(manifest, cache)
    pages = []
    for row in checks["pages"]:
        observation = project.read(cache / row["replay"])["pages"][0]
        # Preserve exact-host snapshots for historical comparison. Separately
        # inspect the www counterpart, even if the article never names the brand.
        if observation.get("html"):
            markup = audit.snapshot(cache, observation["html"])
            alias = alternate(config["site"])
            row["alternate_links"] = list(audit.extract(
                markup, observation["url"], alias, audit.normalized(config["brand"]), set()))
        pages.append({**observation, "url": row["url"], "final_url": observation["url"]})
    replay = cache / "mentions.json"
    project.save(replay, {**config, "pages": pages})
    checks["alternate_only"] = [row["url"] for row in checks["pages"]
                                if row.get("alternate_links") and not row["links"]]
    return checks, mentions.scan(replay)


def destinations(imported, checks, notes, ledger=None):
    """Bound live requests, preserving the full original evidence separately."""
    site = imported["site"]
    evidence, pairs = reclaim.reconcile(imported, checks)
    alias = alternate(site)
    pages = [dict(url=row["url"], state="live", links=row["alternate_links"])
             for row in (checks or {}).get("pages", []) if row.get("alternate_links")]
    if pages:
        extra, _ = reclaim.reconcile(dict(site=alias, pages=pages))
        evidence.update(extra)
    if not evidence:
        return None
    ranked = sorted(evidence, key=lambda url: reclaim.priority(
        dict(evidence[url], url=url, state="pending")))
    safe = [url for url in ranked if public_page(url)]
    eligible = safe[:LIMIT]
    excluded = [url for url in ranked if url not in eligible]
    rows, limited, last_request, attempted = [], set(), {}, []
    for url in eligible:
        host = audit.http_host(url)
        if host in limited:
            excluded.append(url)
            continue
        if host in last_request:
            time.sleep(max(0, last_request[host] + 1 - time.monotonic()))
        last_request[host] = time.monotonic()
        attempted.append(url)
        row = reclaim.probe(url, host)
        if row.get("status") == 429:
            limited.add(host)
            notes.append(f"{host} · HTTP 429")
        rows.append({**row, **evidence[url], "action": reclaim.ACTIONS[row["state"]]})
    if excluded:
        notes.append(f"destinations excluded or over cap · {len(excluded)}")
    counts = Counter(row["state"] for row in rows)
    if ledger is not None:
        total = len(imported.get("targets", [])) + sum(
            len(page["links"]) + len(page.get("alternate_links", []))
            for page in (checks or {}).get("pages", []))
        capped = len(safe) - len(eligible)
        ledger["checked_urls"]["destinations"] = attempted
        ledger["coverage"]["destinations"] = stage(
            "destinations", total, len(attempted), duplicates=total-len(evidence),
            excluded=len(excluded)-capped, over_limit=capped, partial=bool(counts["unknown"]))
    return dict(site=site, mode="live", pair_checks=pairs, excluded=excluded, rate_limited=sorted(limited),
                counts={key: counts[key] for key in reclaim.ACTIONS},
                destinations=sorted(rows, key=reclaim.priority))


def opportunities(discovery, resources, reports, own, language, ledger=None):
    """Prefer briefs based on reviewed pages over guesses from a URL slug."""
    selected = []
    context = [discovery.get("brand", ""), *discovery.get("aliases", []), *discovery.get("topics", [])]
    fields = ("source_url", "title", "input", "output", "value", "effort", "test")
    for brief in discovery.get("briefs", []):
        if not isinstance(brief, dict) or brief.get("source_url") not in resources:
            continue
        if not ideas.actionable(brief):
            continue
        selected.append({k: brief[k] for k in fields} |
                        {"priority": len(selected) + 1, "basis": "page"})
    # Retain the ideas from actual comparisons as well as search candidates.
    # Raw, unscoped inventories can include unrelated products.
    candidates = ideas.suggest(resources, own["urls"] if own else [], language)
    for report in reports:
        candidates.extend(report.get("ideas", []))
    merged, seen, topics = [], set(), set()
    excluded = len(discovery.get("briefs", [])) - len(selected)
    duplicates = 0
    for item in selected + [dict(row, basis="path") for row in candidates]:
        if item["basis"] == "path" and not ideas.relevant(item["source_url"], context):
            excluded += 1
            continue
        key = reclaim.destination_key(item["source_url"]).rstrip("/")
        topic = ideas.resource(key)
        if key in seen or (topic and topic[0] and topic in topics):
            duplicates += 1
            continue
        seen.add(key)
        topics.add(topic)
        merged.append(dict(item, priority=len(merged) + 1))
    if ledger is not None:
        ledger["checked_urls"]["ideas"] = [item["source_url"] for item in merged]
        ledger["coverage"]["ideas"] = stage("ideas", len(discovery.get("briefs", [])) + len(candidates),
                                            len(merged), duplicates=duplicates, excluded=excluded,
                                            reported=min(10, len(merged)))
    return merged


def run(site, discovery, folder, exports=(), language="en", history=None, peer_paths=(), *, homepage=False):
    site = audit.host(site)
    root = prospects.domain(site)
    notes = []
    rival_counts = Counter()
    rivals = competitors(site, discovery.get("competitors", []), notes, rival_counts)
    project.validate({"site": site, "competitors": rivals})
    config = dict(site=site, brand=discovery.get("brand") or root.split(".")[0],
                  aliases=discovery.get("aliases", []))
    repositories = discovery.get("repositories", [])
    ambiguous = discovery.get("ambiguous_aliases", [])
    if not isinstance(repositories, list) or not all(isinstance(r, str) and
            re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", r) for r in repositories):
        raise ValueError("use public owner/repository names")
    if not isinstance(ambiguous, list) or not all(isinstance(v, str) for v in ambiguous):
        raise ValueError("expected ambiguous alias list")
    if not isinstance(config["aliases"], list):
        raise ValueError("expected alias list")
    config["aliases"] = config["aliases"] + repositories
    config["ambiguous_aliases"] = ambiguous
    mentions.terms(config)
    known, previous = set(), []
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
    result = dict(**config, build=fingerprint(), language=language, checked_at=datetime.now(timezone.utc).isoformat(),
                  notes=notes, gsc=None, audit=None, recovery=None, mentions=None,
                  competitors=rivals, sitemaps=[], ideas=[], opportunities=[])
    coverage = result["coverage"] = {"destinations": stage("destinations", 0, 0)}
    checked = result["checked_urls"] = {"destinations": [], "sitemaps": []}
    selection = result["mention_selection"] = dict(shown=0, duplicates=0, excluded=0)
    valid = []
    if exports:
        for path in exports:
            try:
                gsc.load(site, [path])
                valid.append(path)
            except (OSError, ValueError, csv.Error):
                notes.append(f"CSV excluded · {path.name}")
        if valid:
            result["gsc"] = gsc.load(site, valid)
    coverage["gsc"] = stage("gsc", len(exports), len(valid), excluded=len(exports)-len(valid))
    imported = result["gsc"] or {"site": site}
    known.update(imported.get("existing", []))
    tracked = followup.sources(history, peer_paths, site)
    opted = {e["domain"] for path in ([history, *peer_paths] if history else [])
             for e in outreach_tracker.history(path) if e["event"] == "opt_out"}
    groups = [tracked, discovery.get("sources", []), previous, imported.get("sources", [])]
    candidates = list(dict.fromkeys(u for batch in zip_longest(*groups) for u in batch if u))
    eligible = [u for u in candidates if public_page(u) and not prospects.scope_match(
        audit.http_host(u), [root, *opted])]
    urls = eligible[:LIMIT]
    checked["sources"] = urls
    checked["mentions"] = list(urls)
    total = sum(len(group) for group in groups)
    if len(urls) < len(candidates):
        notes.append(f"sources excluded or over cap · {len(candidates)-len(urls)}")
    if urls:
        checks, found = scan_sources(folder, config, urls)
        result.update(audit=checks, mentions=found)
        if baseline:
            result["changes"] = compare_snapshots.compare(baseline, checks)
        for row in checks["pages"]:
            if row["state"] == "live" or row.get("alternate_links"):
                known.update(prospects.domain(audit.http_host(row[key])) for key in ("url", "final_url"))
        for row in found["pages"]:
            if row["state"] == "linked":
                known.update(prospects.domain(audit.http_host(row[key])) for key in ("url", "final_url"))
        selected_hosts = set()
        for row in found["pages"]:
            hosts = [prospects.domain(audit.http_host(row[k])) for k in ("url", "final_url")]
            if row["state"] != "unlinked":
                continue
            if row.get("ambiguous") or any(prospects.scope_match(h, known) for h in hosts):
                selection["excluded"] += 1
            elif any(prospects.scope_match(h, selected_hosts) for h in hosts):
                selection["duplicates"] += 1
            else:
                selection["shown"] += 1
                result["opportunities"].append(row["final_url"])
                selected_hosts.update(hosts)
    coverage["sources"] = stage("sources", total, len(urls), duplicates=total-len(candidates),
                                excluded=len(candidates)-len(eligible), over_limit=len(eligible)-len(urls),
                                partial=bool(urls and checks["counts"]["unknown"]))
    coverage["mentions"] = stage("mentions", len(urls), len(urls),
                                 partial=bool(urls and found["counts"]["unknown"]))
    result["recovery"] = destinations(imported, result["audit"], notes, result)
    robots = {}
    limited = site in (result["recovery"] or {}).get("rate_limited", [])
    own = None if limited else inventory(site, notes, robots)
    targets = list((result["recovery"] or {}).get("destinations", []))
    # Never follow a cross-host redirect. Probe only the requested host independently.
    if (homepage and not limited and len(targets) < LIMIT
            and not any(audit.http_host(t["url"]) == site for t in targets)):
        targets.append(reclaim.probe(f"https://{site}/", site))
    result["landing"] = landing.assess(targets, robots)
    result["own"] = own
    for rival in rivals:
        other = inventory(rival, notes)
        if other:
            checked["sitemaps"].append(rival)
            report = sitemaps.compare(other, own, language=language)
            result["sitemaps"].append(report)
    rival_counts["excluded"] += len(rivals) - len(result["sitemaps"])
    coverage["sitemaps"] = stage("sitemaps", len(discovery.get("competitors", [])), len(result["sitemaps"]),
                                 partial=any(m["comparison"] != "sample" for m in result["sitemaps"]),
                                 **rival_counts)
    pages = [url for url in discovery.get("resources", []) if public_page(url)
             and prospects.scope_match(audit.http_host(url), prospects.domains(rivals))]
    result["resources"] = pages
    result["ideas"] = opportunities(discovery, pages, result["sitemaps"], own, language, result)
    result["evidence"] = opportunity_evidence.analyze(result, discovery, folder, rivals, known)
    result["followup"] = followup.analyze(result, history, peer_paths, folder)
    validate(result)
    project.save(folder / "research.json", result)
    (folder / "report.md").write_text(render(result), encoding="utf-8")
    verify_saved(folder)
    return result


def verify_saved(folder):
    data = project.read(folder / "research.json")
    validate(data)
    markdown = (folder / "report.md").read_text(encoding="utf-8")
    check_markdown(data, markdown, free_report.text)
    if markdown != render(data):
        raise ValueError("Markdown report differs from saved research")
    return data


def render(data):
    def tr(en, ko):
        return ko if data["language"] == "ko" else en

    labels = {
        "live": "링크 확인", "missing": "링크 없음", "lost": "링크 유실", "gone": "출처 페이지 응답 오류",
        "unknown": "확인 불가", "broken": "깨진 링크", "reachable": "정상 응답",
        "redirected": "리디렉션", "external_redirect": "다른 호스트로 리디렉션",
        "confirmed": "일치", "changed": "도착지 변경", "sample": "표본 비교",
        "partial": "부분 표본", "inventory_only": "경쟁사 목록만 확인", "unavailable": "비교 불가",
        "robots.txt unavailable": "robots.txt 조회 실패", "no usable sitemap": "사용 가능한 사이트맵 없음",
        "sources excluded or over cap": "검사 제외 또는 한도 초과 출처 수",
        "destinations excluded or over cap": "검사 제외 또는 한도 초과 도착지 수",
        "CSV excluded": "CSV 제외", "competitor excluded": "경쟁사 제외",
        "alternate host": "다른 호스트", "Low": "낮음", "Medium": "중간", "High": "높음",
    }

    def label(value):
        return tr(value, labels.get(value, value))

    safe = free_report.text
    lines = [f"# {data['site']} · {data['checked_at']}",
             tr("Public sample · No paid API used", "공개 표본 조사 · 유료 API 사용 없음")]
    if "build" in data:
        lines.append("Build `" + data["build"][:12] + "`")
    imported = data["gsc"]
    lines.append("- Search Console · " + (f"{imported['rows']} " + tr("rows", "행") if imported
                 else tr("Skipped, no usable CSV", "사용 가능한 CSV가 없어 생략")))
    checks = data["audit"]
    lines.append("## " + tr("Backlinks", "백링크"))
    if checks:
        for row in checks["pages"]:
            alternate = row.get("alternate_links", [])
            state = label(row["state"])
            if alternate and row["state"] in ("missing", "lost"):
                state = tr("alternate host", "별칭 호스트 링크")
            if row["state"] in ("gone", "unknown"):
                if row["state"] == "gone":
                    state = tr("Source unavailable", "출처 페이지 확인 불가")
                if row.get("status"):
                    state += f" · HTTP {row['status']}"
                if row.get("status") == 200:
                    state += tr(" · Unverified static HTML", " · 정적 HTML 검증 불가")
                elif row.get("reason") == "SSLCertVerificationError":
                    state += tr(" · TLS certificate error", " · TLS 인증서 오류")
            lines.append(f"- {state} · {safe(row['url'])}")
            distinct = {}
            for link in [*row["links"], *alternate]:
                distinct.setdefault(reclaim.destination_key(link["href"]), link["href"])
            lines.extend(f"  - → {safe(url)}" for url in list(distinct.values())[:5])
            if len(distinct) > 5:
                lines.append("  - " + tr("Additional destinations in JSON · ", "JSON에 기록된 추가 도착지 수 · ")
                             + str(len(distinct) - 5))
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
            lines.append(f"- {label(row['state'])} · HTTP {row['status'] or '?'} · {safe(row['url'])} · "
                         + tr("Confirmed sources ", "현재 확인한 출처 ") + str(len(row["confirmed_sources"]))
                         + (" · GSC " + str(row["incoming_links"]) if row["incoming_links"] is not None else ""))
            if row["state"] == "broken":
                lines.append("  - " + tr("Review restoration or a relevant replacement",
                                         "원문 복원 또는 관련 대체 페이지 검토"))
    else:
        lines.append(tr("No eligible destinations", "확인 가능한 도착지 없음"))
    for pair in (recovery or {}).get("pair_checks", [])[:30]:
        current = ", ".join(safe(u) for u in pair["current_targets"][:3]) if pair["state"] == "changed" else ""
        lines.append(f"- GSC {label(pair['state'])} · {safe(pair['source_url'])} → {safe(pair['target_url'])}"
                     + (" · " + current if current else ""))
    lines.append("## " + tr("Brand mentions", "브랜드 언급"))
    if data["mentions"]:
        counts = data["mentions"]["counts"]
        lines.append(tr("Unlinked / Linked / Unknown", "무링크 / 링크 있음 / 확인 불가")
                     + f" · {counts['unlinked']} / {counts['linked']} / {counts['unknown']}")
        for page in data["mentions"]["pages"]:
            if page.get("ambiguous"):
                lines.append("- " + tr("Ambiguous name, verify manually", "동명이름 수동 확인") +
                             " · " + safe(page["match"]) + " · " + safe(page["url"]))
        for url in data["opportunities"]:
            lines.append("- " + tr("Review ", "검토 대상 ") + safe(url))
    else:
        lines.append(tr("No candidate pages", "후보 페이지 없음"))
    lines.append("## " + tr("Sitemap samples", "사이트맵 표본"))
    if data["own"]:
        lines.append(f"- {data['site']} · {data['own']['url_count']}" + tr(" URLs", "개 URL")
                     + (" · " + label("partial") if data["own"]["partial"] else ""))
    if not data["sitemaps"]:
        lines.append(tr("No usable competitor inventory", "비교 가능한 경쟁사 사이트맵 없음"))
    for report in data["sitemaps"]:
        other = report["competitor"]
        lines.append(f"- {other['host']} · {other['url_count']}" + tr(" URLs", "개 URL")
                     + " · " + label(report["comparison"]))
        if report["comparison"] in ("partial", "sample"):
            lines.append("  - " + tr("Rival-only sample paths ", "경쟁사 표본에만 있는 경로 ")
                         + str(len(report["competitor_only_paths"])))
            lines.extend("  - " + safe(path) for path in report["competitor_only_paths"][:5])
    lines.append("## " + tr("Resource ideas to validate", "검증이 필요한 무료 도구 및 콘텐츠 아이디어"))
    if not data["ideas"]:
        lines.append(tr("Insufficient URL evidence", "판단할 URL 근거 부족"))
    if len(data["ideas"]) > 10:
        lines.append(tr("Showing the first 10. Total in JSON · ", "상위 10개 표시 · JSON 전체 후보 수 ")
                     + str(len(data["ideas"])))
    for idea in data["ideas"][:10]:
        lines.append(f"{idea['priority']}. {safe(idea['title'])} · {safe(label(idea['effort']))}")
        if idea["basis"] == "path":
            lines.append("   - " + tr("Based on URL labels only. Verify the pages first.",
                                      "URL 표기만으로 추정한 후보입니다. 페이지 내용을 먼저 확인하세요."))
        lines.append(f"   - {safe(idea['input'])} → {safe(idea['output'])}")
        lines.extend("   - " + safe(idea[key]) for key in ("value", "test", "source_url"))
    if "landing" in data:
        lines.extend(landing.render(data["landing"], data["language"]))
        lines.extend(opportunity_evidence.render(data["evidence"], data["language"]))
        lines.extend(followup.render(data["followup"], data["language"]))
    if "coverage" in data:
        lines.extend(summary(data))
    if data["notes"]:
        lines.append("## " + tr("Coverage limits", "조사 범위 제한"))
        for note in data["notes"]:
            lines.append("- " + safe(" · ".join(label(part) for part in note.split(" · "))))
    return "\n\n".join(lines) + "\n"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("site")
    cli.add_argument("--live", action="store_true", required=True)
    cli.add_argument("--discovery", type=Path, required=True)
    cli.add_argument("--gsc", type=Path, action="append", default=[])
    cli.add_argument("--language", choices=["en", "ko"], default="en")
    cli.add_argument("--project", type=Path)
    cli.add_argument("--peer-project", type=Path, action="append", default=[])
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    try:
        folder = args.output or Path(tempfile.mkdtemp(prefix="compass-")) / "results"
        run(args.site, project.read(args.discovery), folder, args.gsc, args.language, args.project, args.peer_project, homepage=True)
        print(folder / "report.md")
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
