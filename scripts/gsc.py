"""Import Search Console external link CSVs without account access or network requests."""
import argparse
import csv
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

if __package__:
    from .audit import host, http_host
    from .prospects import domain, require, scope_match
else:
    from audit import host, http_host
    from prospects import domain, require, scope_match


def key(label):
    return re.sub(r"[\s_()\-]+", "", label.casefold())


LABELS = {
    "source": ("linking page", "linking URL", "source page", "source URL", "referring page",
               "referring URL", "source", "링크를 포함한 페이지", "링크가 포함된 페이지",
               "링크 페이지", "링크하는 페이지", "소스 페이지", "소스 URL", "출처 URL", "링크 URL"),
    "target": ("target page", "target URL", "target", "linked page", "destination URL",
               "대상 페이지", "대상 URL", "타겟 URL", "링크된 페이지"),
    "actual": ("target URL (if different)", "대상 URL(다른 경우)", "대상 URL(다를 경우)"),
    "domain": ("linking site", "site", "sites", "domain", "referring domain", "링크 사이트",
               "링크하는 사이트", "사이트", "도메인"),
    "incoming": ("incoming links", "inbound links", "수신 링크", "유입 링크", "들어오는 링크"),
    "generic": ("URL", "page", "link", "links", "페이지", "링크"),
}
ROLES = {key(name): role for role, names in LABELS.items() for name in names}


def columns(header):
    """Ignore count columns such as Links when the table already identifies the row."""
    mapped = {}
    for index, label in enumerate(header):
        role = ROLES.get(key(label))
        if role:
            require(role not in mapped, f"ambiguous {role} columns")
            mapped[role] = index
    if any(r in mapped for r in ("domain", "target", "source")):
        mapped.pop("generic", None)
    require(set(mapped) - {"actual", "incoming"}, "unsupported external links CSV header")
    return mapped


def checked_url(value):
    require(not any(ord(c) < 32 or ord(c) == 127 for c in value), "control character in URL")
    name = http_host(value)
    domain(name)
    return name


def external(name, site):
    normalized = domain(name)
    require(not scope_match(normalized, [domain(site)]), "expected an external source")
    return normalized


def table(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        header = stream.readline()
        sep = max((",", "\t", ";"), key=header.count)
        stream.seek(0)
        reader = csv.reader(stream, delimiter=sep, strict=True)
        names = next(reader, [])
        lookup = columns(names)
        for row in reader:
            if not row:
                continue
            require(len(row) == len(names), f"bad column count at line {reader.line_num}")
            fields = {role: row[i].strip() for role, i in lookup.items()}
            # In localized summary tables, labels for counts can have the same
            # singular form as the URL/domain label on a drill-down page.
            for role in ("domain", "source", "target"):
                if role in lookup and lookup[role] > 0 and re.fullmatch(
                        r"[0-9][0-9.,\s]*", fields[role]):
                    fields.pop(role)
            yield fields


def load(site, paths, target=None):
    """Return distinct URLs and observed pairs, never a Cartesian product of separate lists."""
    site = host(site)
    domain(site)
    require(paths, "provide at least one CSV")
    if target is not None:
        require(len(paths) == 1 and checked_url(target) == site,
                "--target requires one drill-down CSV and an exact site target")
    sources, targets, existing, pairs = set(), set(), set(), set()
    incoming = {}
    coverage = dict(source_rows=0, target_rows=0, domain_rows=0, paired_rows=0)
    rows = 0
    for path in paths:
        for row in table(path):
            source = row.get("source")
            destination = row.get("actual") or row.get("target")
            if "generic" in row:
                value = row["generic"]
                if "actual" not in row and checked_url(value) == site:
                    destination = value
                else:
                    source = value
            if target is not None:
                require(source and "target" not in row,
                        "--target only applies to a source list for one selected target")
                destination = destination or target
            if source is not None:
                existing.add(external(checked_url(source), site))
                sources.add(source)
                coverage["source_rows"] += 1
            if destination:
                require(checked_url(destination) == site, "target hostname differs from --site")
                targets.add(destination)
                if row.get("incoming") and not source:
                    count = row["incoming"]
                    require(re.fullmatch(r"[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+", count),
                            "expected an integer Incoming links count")
                    # Multiple exports may overlap. Never sum them.
                    incoming[destination] = max(incoming.get(destination, 0), int(count.replace(",", "")))
                coverage["target_rows"] += 1
            if "domain" in row:
                name = row["domain"]
                if "://" in name:
                    parts = urlsplit(name)
                    require(parts.path in ("", "/") and not parts.query and not parts.fragment,
                            "expected a linking site, not a page")
                    name = checked_url(name)
                existing.add(external(name, site))
                coverage["domain_rows"] += 1
            require(source or destination or "domain" in row, "no source, domain or target in row")
            if source and destination:
                pairs.add((source, destination))
                coverage["paired_rows"] += 1
            rows += 1
    coverage.update(unpaired_sources=len(sources - {a for a, _ in pairs}),
                    unpaired_targets=len(targets - {b for _, b in pairs}))
    return {
        "site": site, "sources": sorted(sources), "targets": sorted(targets),
        "incoming_links": incoming,
        "existing": sorted(existing), "rows": rows, "coverage": coverage,
        "links": [{"source_url": a, "target_url": b} for a, b in sorted(pairs)],
        "manifest": {"site": site, "pages": [{"url": url} for url in sorted(sources)]},
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--site", required=True, help="exact target hostname including www if present")
    cli.add_argument("files", type=Path, nargs="+")
    cli.add_argument("--target", help="selected page for one filtered linking-page export")
    cli.add_argument("--manifest", type=Path, help="save a fresh source manifest for verify_links.py")
    args = cli.parse_args()
    try:
        result = load(args.site, args.files, args.target)
        if args.manifest:
            require(1 <= len(result["sources"]) <= 100,
                    "manifest needs 1–100 sources; omit --manifest and split large lists")
            with args.manifest.open("x", encoding="utf-8") as stream:
                json.dump(result["manifest"], stream, indent=2, ensure_ascii=False)
                stream.write("\n")
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, csv.Error, OSError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
