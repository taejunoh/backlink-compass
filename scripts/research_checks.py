"""Reconcile each free stage before publishing a local report."""
from collections import Counter

STAGES = {
    "gsc": ("CSV files", "CSV 파일"),
    "sources": ("Source pages", "출처 페이지"),
    "destinations": ("Destinations", "도착지"),
    "mentions": ("Mention checks", "언급 검사"),
    "sitemaps": ("Competitor maps", "경쟁사 사이트맵"),
    "ideas": ("Idea candidates", "아이디어 후보"),
}
REASONS = {
    "gsc": ("No usable CSV or some files excluded", "CSV 없음 또는 일부 파일 제외"),
    "sources": ("No eligible pages, exclusions or unavailable responses", "출처 부족, 제외 또는 응답 확인 불가"),
    "destinations": ("No eligible targets, exclusions or unavailable responses", "도착지 부족, 제외 또는 응답 확인 불가"),
    "mentions": ("No pages or incomplete HTML", "페이지 없음 또는 HTML 확인 불가"),
    "sitemaps": ("No rival or incomplete inventory", "경쟁사 없음 또는 목록 불완전"),
    "ideas": ("Insufficient evidence or filtered proposals", "근거 부족 또는 후보 필터링"),
}


def stage(name, collected, processed, *, duplicates=0, excluded=0, over_limit=0,
          reported=None, partial=False):
    status = "skipped" if not processed else "partial" if partial or excluded or over_limit else "complete"
    return dict(collected=collected, duplicates=duplicates, excluded=excluded, over_limit=over_limit,
                processed=processed, reported=processed if reported is None else reported,
                status=status, reason=name if status != "complete" else None)


def require(condition, name):
    if not condition:
        raise ValueError(f"research coverage mismatch · {name}")


def validate(data):
    require(isinstance(data, dict) and isinstance(data.get("coverage"), dict), "missing coverage, regenerate report")
    coverage = data["coverage"]
    require(set(coverage) == set(STAGES), "stages")
    for name, row in coverage.items():
        for field in ("collected", "duplicates", "excluded", "over_limit", "processed", "reported"):
            require(type(row[field]) is int and row[field] >= 0, name)
        require(row["collected"] == sum(row[k] for k in ("duplicates", "excluded", "over_limit", "processed")), name)
        require(row["status"] in ("skipped", "partial", "complete"), name)
        require((row["status"] == "skipped") == (row["processed"] == 0), name)
        require(row["reason"] == (None if row["status"] == "complete" else name), name)
    if "evidence" in data or "landing" in data or "followup" in data:
        evidence = data["evidence"]
        pages = evidence["pages"]
        require(len(pages) + len(evidence["unknown"]) == coverage["sources"]["processed"], "evidence count")
        require(all(p["score"] == sum(p["components"].values()) for p in pages), "score breakdown")
        require(pages == sorted(pages, key=lambda p: (-p["score"], p["url"])), "ranking")
        require(evidence["priority"] == list(dict.fromkeys(p["url"] for p in pages
                                                          if p["state"] == "candidate")), "priorities")
        require([w["days"] for w in data["followup"]["windows"]] == [7, 14, 30], "comparison windows")
        targets = [r["url"] for r in data["landing"]]
        expected = [r["url"] for r in (data.get("recovery") or {}).get("destinations", [])]
        require(targets in (expected, expected + ["https://" + data["site"] + "/"])
                and len(targets) <= 20 and len(set(targets)) == len(targets), "landing checks")
    require(bool(data["gsc"]) == bool(coverage["gsc"]["processed"]), "gsc")
    for name, key, field in (("sources", "audit", "pages"), ("mentions", "mentions", "pages"),
                             ("destinations", "recovery", "destinations")):
        item = data[key] or {}
        rows = item.get(field, [])
        urls = [r["url"] for r in rows]
        require(len(set(urls)) == len(urls) == coverage[name]["processed"], name)
        require(set(urls) == set(data["checked_urls"][name]), name)
        require(Counter(r["state"] for r in rows) == Counter(item.get("counts", {})), name)
    require(data["checked_urls"]["sources"] == data["checked_urls"]["mentions"], "source and mention samples")
    require([r["competitor"]["host"] for r in data["sitemaps"]] == data["checked_urls"]["sitemaps"], "sitemaps")
    require(len(data["sitemaps"]) == coverage["sitemaps"]["processed"], "sitemaps")
    require([r["source_url"] for r in data["ideas"]] == data["checked_urls"]["ideas"], "ideas")
    require(len(data["ideas"]) == coverage["ideas"]["processed"], "ideas")
    for name, row in coverage.items():
        expected = min(10, row["processed"]) if name == "ideas" else row["processed"]
        require(row["reported"] == expected, name)
    require(len(data["opportunities"]) == data["mention_selection"]["shown"], "mention selection")
    require(sum(data["mention_selection"].values()) ==
            (data["mentions"] or {}).get("counts", {}).get("unlinked", 0), "unlinked mentions")


def summary(data):
    ko = data["language"] == "ko"
    lines = ["## 조사 단계별 집계" if ko else "## Stage coverage",
             ("| 단계 | 수집 | 중복 | 제외 | 한도 초과 | 처리 | 보고 | 상태 |" if ko else
              "| Stage | Collected | Duplicate | Excluded | Over cap | Processed | Reported | Status |")
             + "\n|---|---:|---:|---:|---:|---:|---:|---|"]
    for name, titles in STAGES.items():
        row = data["coverage"][name]
        state = row["status"]
        label = {"complete": "완료", "partial": "부분", "skipped": "생략"}[state] if ko else state
        if row["reason"]:
            label += " · " + REASONS[name][ko]
        values = [str(row[k]) for k in ("collected", "duplicates", "excluded", "over_limit", "processed", "reported")]
        lines[-1] += "\n| " + " | ".join([titles[ko], *values, label]) + " |"
    selection = data["mention_selection"]
    lines.append(("무링크 후보 · 표시 / 중복 / 제외 " if ko else "Unlinked leads · shown / duplicate / excluded ")
                 + " / ".join(str(selection[k]) for k in ("shown", "duplicates", "excluded")))
    return lines


def fingerprint():
    """Identify the installed logic and guidance even outside a Git checkout."""
    from hashlib import sha256
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    digest = sha256()
    for pattern in ("SKILL.md", "agents/*.yaml", "scripts/*.py", "references/*.md"):
        for path in sorted(root.glob(pattern)):
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def check_markdown(data, markdown, escape):
    """Check displayed evidence independently of the renderer."""
    ko = data["language"] == "ko"
    sections = ("백링크", "도착지 복구", "브랜드 언급", "사이트맵 표본", "검증이 필요한 무료 도구 및 콘텐츠 아이디어",
                "조사 단계별 집계") if ko else (
        "Backlinks", "Destination recovery", "Brand mentions", "Sitemap samples",
        "Resource ideas to validate", "Stage coverage")
    lines = markdown.splitlines()
    require("Search Console · " in markdown, "CSV report")
    pos = [lines.index("## " + heading) for heading in sections] + [len(lines)]
    require(pos == sorted(pos), "report order")
    for i, field in enumerate(("sources", "destinations", "mentions", "sitemaps", "ideas")):
        section = lines[pos[i]+1:pos[i+1]]
        expected = data["opportunities"] if field == "mentions" else data["checked_urls"][field]
        if field == "ideas":
            expected = expected[:10]
        for value in expected:
            if field == "sitemaps":
                require(any(line.startswith(f"- {value} · ") for line in section), field)
            else:
                require(any(line.endswith(" " + escape(value)) or " · " + escape(value) + " · " in line
                            for line in section), field)
    for stage_name, labels in STAGES.items():
        rows = [line for line in lines[pos[-2]:] if line.startswith("| " + labels[ko] + " |")]
        require(len(rows) == 1, "coverage table")
        cells = [value.strip() for value in rows[0].split("|")[2:-1]]
        row = data["coverage"][stage_name]
        counts = ("collected", "duplicates", "excluded", "over_limit", "processed", "reported")
        require(cells[:-1] == [str(row[k]) for k in counts], stage_name)
        state = row["status"]
        expected = {"complete": "완료", "partial": "부분", "skipped": "생략"}[state] if ko else state
        if state != "complete":
            expected += " · " + REASONS[stage_name][ko]
        require(cells[-1] == expected, stage_name)
