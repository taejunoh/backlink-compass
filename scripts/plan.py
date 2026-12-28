"""Generate Treg MCP arguments for a bounded, first-page search. No I/O except stdout."""
import argparse
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from itertools import combinations
import json
import re

LIST = 'seranking.web.backlinks.list'
ENDPOINT = 'dataforseo.backlinks-domain-intersection-live'


def domain(raw):
    name = raw.strip().lower().removesuffix('.').removeprefix('www.')
    name = name.encode('idna').decode('ascii')
    labels = name.split('.')
    if (len(name) > 253 or len(labels) < 2 or labels[-1].isdigit()
            or not all(re.fullmatch('[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', x) for x in labels)):
        raise ValueError('use domain names without a scheme, path, or port')
    return name


def money(value):
    n = Decimal(str(value))
    if not n.is_finite() or n < 0 or n > 1000000 or n.as_tuple().exponent < -12:
        raise ValueError('expected nonnegative USD amount with at most 12 decimal places')
    return n


def plan(site, competitors, limit, fee, rate, budget, provider="dataforseo"):
    site = domain(site)
    rivals = [domain(x) for x in competitors]
    targets = [site, *rivals]
    if provider not in ("dataforseo", "seranking"):
        raise ValueError("unknown provider")
    minimum = 2 if provider == "dataforseo" else 1
    if not minimum <= len(rivals) <= 10 or not 1 <= limit <= 1000:
        raise ValueError(f'use {minimum}–10 rivals and a limit from 1 to 1000')
    for a, b in combinations(targets, 2):
        if a == b or a.endswith('.' + b) or b.endswith('.' + a):
            raise ValueError('target scopes must be distinct and non-overlapping')
    cap = (money(fee) + limit * money(rate)).quantize(Decimal('0.000001'), rounding=ROUND_CEILING)
    if not cap:
        raise ValueError('use the :free endpoint directly for free-only requests')
    lists = provider == "seranking"
    total = cap * (len(rivals) if lists else len(rivals) * (len(rivals) - 1) // 2)
    allowed = total <= money(budget)
    calls = []
    if allowed and lists:
        calls = [dict(endpoint_id=LIST, max_cost_usd=float(cap),
                      params=dict(target=rival, mode="domain", limit=limit))
                 for rival in rivals]
    elif allowed:
        for a, b in combinations(rivals, 2):
            calls.append(dict(endpoint_id=ENDPOINT, max_cost_usd=float(cap), params=[dict(
                targets={'1': a, '2': b}, exclude_targets=[site], include_subdomains=True,
                exclude_internal_backlinks=True, limit=limit)]))
    return dict(site=site, competitors=rivals, ceiling_usd=str(total),
                within_budget=allowed, calls=calls)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site')
    parser.add_argument('competitors', nargs='+')
    parser.add_argument('--provider', choices=['dataforseo','seranking'], default='dataforseo')
    parser.add_argument('--limit', type=int, default=100)
    for flag in ('fee', 'rate', 'budget'):
        parser.add_argument('--' + flag, required=True, help='USD ' + {
            'fee': 'per call', 'rate': 'per returned row or domain', 'budget': 'remaining for this batch'
        }[flag])
    try:
        print(json.dumps(plan(**vars(parser.parse_args())), indent=2, allow_nan=False))
    except (ValueError, InvalidOperation) as exc:
        parser.error(str(exc))
