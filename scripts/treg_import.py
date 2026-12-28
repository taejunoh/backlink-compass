"""Normalize Treg structuredContent without credentials or another network call."""
import argparse
import csv
import io
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

if __package__:
    from . import plan, project, prospects, score_prospects
else:
    import plan
    import project
    import prospects
    import score_prospects

LIST = plan.LIST


def load_calls(config, paths):
    site = prospects.domain(config["site"])
    rivals = config["competitors"]
    pairs, calls, rows = [], {}, []
    endpoint = None
    for path in paths:
        payload = project.read(path)
        data = payload.get("structuredContent", payload)
        call_id = data.get("call_id")
        if not isinstance(call_id, str) or not call_id.strip() or call_id in calls:
            raise ValueError("missing or duplicate MCP call ID")
        if data.get("status") != 200 or data.get("error") or data.get("upstream_failed"):
            raise ValueError("MCP failure: reconcile billing before continuing")
        price = data.get("cost_usd")
        if price is None:
            raise ValueError("unknown MCP charge: reconcile billing first")
        calls[call_id] = str(plan.money(price))
        current = data["endpoint_id"].removesuffix(":free")
        if endpoint is not None and endpoint != current:
            raise ValueError("use a single provider per import")
        endpoint = current
        body = data["body"]
        if isinstance(body, str):
            body = json.loads(body)
        if endpoint == plan.ENDPOINT:
            request = body["tasks"][0]["data"]
            if site not in prospects.domains(request.get("exclude_targets", [])):
                raise ValueError("site exclusion missing from intersection request")
            pairs.append({"targets": list(request["targets"].values()), "response": body})
        elif endpoint == LIST:
            if not isinstance(body["backlinks"], list):
                raise ValueError("missing backlinks array")
            for link in body["backlinks"]:
                rows.append([link["url_from"], link["url_to"], link.get("anchor"),
                             "SE Ranking", link.get("first_seen")])
        else:
            raise ValueError("unsupported Treg endpoint")
    if not calls:
        raise ValueError("no calls supplied")
    if pairs:
        result = prospects.merge({**config, "pairs": pairs})
    else:
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(["source_url", "target_url", "anchor", "provider", "first_seen"])
        writer.writerows(rows)
        stream.seek(0)
        result = score_prospects.from_csv(site, rivals, config["existing"], [stream])
        result["coverage"].update(source=LIST, rows=len(rows),
                                  source_hosts=len({score_prospects.url_host(r[0]) for r in rows}))
    result["coverage"]["source"] = endpoint
    result["charges"] = calls
    result["cost_usd"] = str(sum(map(Decimal, calls.values())))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("profile", type=Path)
    cli.add_argument("responses", nargs="+", type=Path)
    args = cli.parse_args()
    try:
        report = load_calls(project.validate(project.read(args.profile)), args.responses)
        print(json.dumps(report, indent=2))
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, OSError,
            InvalidOperation, csv.Error) as exc:
        cli.error(str(exc))
