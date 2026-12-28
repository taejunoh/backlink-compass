"""Rank referring domains from a merged report or normalized backlink CSVs. Offline."""

import argparse
import csv
from contextlib import nullcontext
from itertools import combinations
import json
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .prospects import domain, domains, require, scope_match
else:
    from prospects import domain, domains, require, scope_match


def url_host(url):
    require(isinstance(url, str) and not any(c.isspace() or ord(c) < 32 or c == "\\"
                                             for c in url), "invalid URL")
    parts = urlsplit(url)
    require(parts.scheme in ("http", "https") and parts.username is None,
            "expected an HTTP(S) URL without credentials")
    _ = parts.port
    return domain(parts.hostname)


def from_csv(site, competitors, existing, paths):
    """Combine row exports, keeping observations separate from editorial review."""
    site = domain(site)
    rivals = sorted(domains(competitors))
    require(paths and rivals, "provide exports and at least one competitor")
    for left, right in combinations([site, *rivals], 2):
        require(not scope_match(left, [right]) and not scope_match(right, [left]),
                "overlapping site and competitor scopes")
    blocked = {site, *rivals, *domains(existing)}
    observations = {}
    covered = set()
    for path in paths:
        source_file = (nullcontext(path) if hasattr(path, "read")
                       else Path(path).open(encoding="utf-8-sig", newline=""))
        with source_file as stream:
            reader = csv.DictReader(stream, strict=True)
            headers = reader.fieldnames or []
            require(len(set(headers)) == len(headers)
                    and {"source_url", "target_url"} <= set(headers),
                    "CSV needs unique headers including source_url,target_url")
            for row in reader:
                require(None not in row and None not in row.values(),
                        f"inconsistent columns at CSV line {reader.line_num}")
                source = url_host(row["source_url"])
                target = url_host(row["target_url"])
                if scope_match(target, [site]):
                    blocked.add(source)
                    continue
                rival = next((r for r in rivals if scope_match(target, [r])), None)
                require(rival, f"unexpected target at CSV line {reader.line_num}")
                covered.add(rival)
                values = tuple((k, row[k]) for k in
                               ("source_url", "target_url", "anchor", "provider", "first_seen")
                               if k in row)
                observations.setdefault(source, {}).setdefault(rival, set()).add(values)

    candidates = []
    for source, by_rival in observations.items():
        if len(by_rival) < min(2, len(rivals)) or scope_match(source, blocked):
            continue
        matches = sorted(by_rival)
        candidates.append({
            "domain": source, "competitors": matches,
            "observed_pairs": [list(p) for p in combinations(matches, 2)],
            "observations": [dict(record) for r in matches for record in sorted(by_rival[r])],
        })
    candidates.sort(key=lambda x: (-len(x["competitors"]), x["domain"]))
    expected = set(combinations(rivals, 2))
    observed = set(combinations(sorted(covered), 2))
    return {"site": site, "candidates": candidates, "coverage": {
        "source": "csv", "pairs_expected": len(expected), "pairs_observed": len(observed),
        "missing_pairs": [list(pair) for pair in sorted(expected - observed)],
        "missing_competitors": sorted(set(rivals) - covered), "pages": [],
    }}


def score(report, evidence=None):
    """Order by eligibility, then points and hostname. Never infer a vendor score."""
    site = domain(report["site"])
    if evidence is None:
        evidence = {}
    require(isinstance(evidence, dict), "evidence must be keyed by domain")
    reviews = {domain(k): v for k, v in evidence.items()}
    require(len(reviews) == len(evidence), "duplicate evidence for the same host")
    results = []
    exclusions = ("paid", "farm", "opt_out", "already_linked")
    for item in report["candidates"]:
        host = domain(item["domain"])
        rivals = sorted(set(domains(item["competitors"])))
        require(rivals and not scope_match(host, [site, *rivals]), "invalid candidate")
        review = reviews.get(host, {})
        require(isinstance(review, dict), "expected a review object")
        for field in ("verified", "relevant", *exclusions):
            require(type(review.get(field, False)) is bool, f"{field} must be boolean")
        benefit = review.get("reader_benefit", "")
        require(isinstance(benefit, str), "reader_benefit must be text")
        benefit = benefit.strip()
        source, target = review.get("source_url"), review.get("target_url")
        if source is not None:
            require(url_host(source) == host, f"wrong source for {host}")
        if target is not None:
            require(scope_match(url_host(target), rivals), f"wrong target for {host}")
        verified = bool(review.get("verified") and source and target)
        relevant = review.get("relevant", False)
        blocked = [k for k in exclusions if review.get(k)]
        if review.get("relevant") is False:
            blocked.append("off_topic")
        points = min(30, 10 * len(rivals))
        reasons = [f"+{points} for {len(rivals)} distinct competitors"]
        for ok, weight, label in [(verified, 35, "verified citation"),
                                  (relevant, 20, "topic fit"),
                                  (bool(benefit), 15, "reader benefit")]:
            if ok:
                points += weight
                reasons.append(f"+{weight} {label}")
            else:
                reasons.append(f"missing {label}")
        if blocked:
            reasons.append("excluded: " + ", ".join(blocked))
        results.append({**item, "domain": host, "competitors": rivals,
                        "score": 0 if blocked else points,
                        "eligible": bool(verified and relevant and benefit and not blocked),
                        "reasons": reasons, "source_url": source, "target_url": target,
                        "reader_benefit": benefit})
    return sorted(results, key=lambda row: (not row["eligible"], -row["score"], row["domain"]))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path, nargs="?", help="JSON from prospects.py")
    cli.add_argument("--csv", type=Path, nargs="+", help="normalized backlink exports")
    cli.add_argument("--site")
    cli.add_argument("--competitors", nargs="+")
    cli.add_argument("--existing", nargs="+", default=[])
    cli.add_argument("--evidence", type=Path)
    args = cli.parse_args()
    if args.csv:
        if args.report or not args.site or not args.competitors:
            cli.error("--csv requires --site and --competitors, without a report")
    elif not args.report or args.site or args.competitors or args.existing:
        cli.error("supply a report or use --csv with site options")
    try:
        report = (from_csv(args.site, args.competitors, args.existing, args.csv)
                  if args.csv else json.loads(args.report.read_text(encoding="utf-8")))
        evidence = json.loads(args.evidence.read_text(encoding="utf-8")) if args.evidence else None
        print(json.dumps({**report, "candidates": score(report, evidence)}, indent=2))
    except (OSError, csv.Error, ValueError, TypeError, KeyError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
