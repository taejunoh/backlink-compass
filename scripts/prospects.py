"""Merge native DataForSEO domain_intersection responses without network access."""

import argparse
import itertools
import json
import re
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def domain(value):
    require(isinstance(value, str), "expected a domain string")
    host = value.strip().removesuffix(".").encode("idna").decode("ascii").lower()
    host = host.removeprefix("www.")
    labels = host.split(".")
    require(len(host) <= 253 and len(labels) >= 2 and not labels[-1].isdigit()
            and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                    for label in labels), "expected a bare domain, without URL or port")
    return host


def domains(values):
    require(isinstance(values, list), "expected a list of domains")
    return [domain(value) for value in values]


def scope_match(host, roots):
    labels = host.split(".")
    return any(".".join(labels[i:]) in roots for i in range(len(labels) - 1))


def count(value):
    require(type(value) is int and value >= 0, "invalid provider count")
    return value


def page(response, pair, site):
    require(response["status_code"] == 20000 and not response.get("tasks_error"),
            "provider returned an error")
    tasks = response["tasks"]
    require(isinstance(tasks, list) and len(tasks) == 1, "expected one task per response")
    task = tasks[0]
    require(task["status_code"] == 20000, "intersection task failed")
    data = task.get("data", {})
    require(data.get("function", "domain_intersection") == "domain_intersection",
            "wrong provider operation")
    results = task["result"]
    require(isinstance(results, list) and len(results) == 1, "expected one result per task")
    result = results[0]
    targets = result.get("targets", data.get("targets"))
    for mapping in (targets, data.get("targets", targets)):
        require(isinstance(mapping, dict) and set(mapping) == {"1", "2"}
                and sorted(domains(list(mapping.values()))) == list(pair),
                "provider targets do not match the declared pair")
    total = count(result["total_count"])
    items = result["items"]
    if items is None and total == 0:
        items = []
    require(isinstance(items, list) and len(items) == count(result["items_count"])
            and len(items) <= total, "missing or truncated provider items")
    meta = {"targets": list(pair), "returned": len(items), "total": total,
            "site_excluded_in_request": site in domains(data.get("exclude_targets") or [])}
    return meta, items


def referring_domain(item):
    row = item["domain_intersection"]
    require(isinstance(row, dict) and set(row) == {"1", "2"},
            "expected two domain_intersection entries")
    hosts = {domain(record["target"]) for record in row.values()}
    require(len(hosts) == 1, "inconsistent referring domains in one intersection")
    if any(record.get("lost_date") or count(record["backlinks"]) == 0
           for record in row.values()):
        return None
    return hosts.pop()


def merge(payload):
    site = domain(payload["site"])
    rivals = domains(payload["competitors"])
    require(len(set(rivals)) == len(rivals) >= 2 and site not in rivals,
            "supply at least two distinct competitors different from your site")
    blocked = {site, *rivals, *domains(payload.get("existing", []))}
    expected = set(itertools.combinations(sorted(rivals), 2))
    pairs = payload["pairs"]
    require(isinstance(pairs, list) and pairs, "supply at least one pair response")
    seen = set()
    pages = []
    sources = {}
    for entry in pairs:
        pair = tuple(sorted(domains(entry["targets"])))
        require(pair in expected, "unknown or repeated competitor in pair")
        meta, items = page(entry["response"], pair, site)
        pages.append(meta)
        seen.add(pair)
        for item in items:
            host = referring_domain(item)
            if host and not scope_match(host, blocked):
                sources.setdefault(host, set()).add(pair)

    candidates = [
        {"domain": host, "competitors": sorted(set().union(*matches)),
         "observed_pairs": [list(pair) for pair in sorted(matches)]}
        for host, matches in sources.items()
    ]
    candidates.sort(key=lambda row: (-len(row["competitors"]), row["domain"]))
    return {
        "site": site,
        "coverage": {"pairs_observed": len(seen), "pairs_expected": len(expected),
                     "missing_pairs": [list(pair) for pair in sorted(expected - seen)],
                     "pages": pages},
        "candidates": candidates,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON file in the examples/gaps.json format")
    args = parser.parse_args()
    try:
        report = merge(json.loads(args.input.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        parser.error(f"invalid input or DataForSEO response: {error}")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
