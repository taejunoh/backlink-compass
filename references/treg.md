# From Treg to a shortlist

Use the connected Treg MCP tools. Codex performs the actual MCP calls. Planning and import are offline. A separate opt-in verifier fetches public HTML. A sample, cache hit or catalog listing does not prove current page contents.

## Quote and budget

1. For live research, locate `catalog_search`, `catalog_get`, `call` and `call_result` on the treg server. Check authentication. If unavailable, use exports or report how to connect at https://treg.to/mcp/. Never request a pasted token. Relay any Treg user_notice with its link.
2. Search for “dataforseo backlinks domain intersection live”. Inspect `catalog_get` for `dataforseo.backlinks-domain-intersection-live`. Confirm required params, one-task array, cost currency, call_fee, per-domain value, limit and availability. Use fresh prices. Stop if the unit, schema or pricing has changed until a new quote is understood.
3. Default to a quote when the user has not authorized paid work. For free-only live work use a supported `:free` endpoint and never fall back to paid. For an authorized budget, announce the expected total and caps before a batch. Reuse approval within its scope. Reserve room for page discovery or clearly label the quote intersections-only. The planner covers one page per pair, including subdomains, and sends nothing.

Example with illustrative USD prices. Run from the skill root, replacing all values from the catalog and user scope.

```sh
python3 -B scripts/plan.py studio.example alpha.example beta.example gamma.example \
  --fee 0.024 --rate 0.000036 --limit 100 --budget 0.09
```

The example returns three call objects, with a combined ceiling of $0.082800. A smaller budget than the ceiling returns no calls. Require within_budget to be true before dispatch. A valid over-budget estimate still exits successfully. The input accepts 2–10 non-overlapping domains and limits 1–1000. Each pair is queried separately so sites shared by any two rivals qualify. If the budget is tight, offer a smaller page size or fewer pairs with explicit coverage limits.

## Lower-cost list sampling

If the provider intersection is unaffordable or only one rival is supplied, search for backlinks and check catalog_get for `seranking.web.backlinks.list`. Confirm the price per returned row in USD, available balance, limits and authorization before calling. The following example assumes a zero base fee and an illustrative row price. Never silently switch from a free request to paid work.

```sh
python3 -B scripts/project.py "$PROJECT" plan --provider seranking \
  --limit 3 --fee 0 --rate 0.000179 --budget 0.001074
```

This budget fits two rivals at the example price. Call each returned object only after checking within_budget. SE Ranking returns an independent list for each rival. The importer groups source hosts locally across distinct rival targets. A tiny sample often has zero overlap. Supply known referring hosts in existing. Missing own-site data means the shortlist still needs an own-site check. Do not equate this with a full provider-side intersection.

## Import MCP receipts

Save each successful, complete MCP structuredContent JSON under a fresh private filename. The importer accepts either that object or an outer structuredContent wrapper. Keep endpoint_id, call_id, status, cost_usd and body intact. Carry over user_notice to the user before import. Use one endpoint per batch and avoid response projections that drop data. The caller should check every requested rival against the observed coverage.

```sh
python3 -B scripts/treg_import.py "$PROJECT/config.json" receipt-a.json receipt-b.json
```

DataForSEO needs its full task envelope with request targets and site exclusion. SE Ranking needs body.backlinks rows with url_from and url_to. Use the same receipts with [weekly_report.py](projects.md) to record charges once. A standalone preview does not record spend. Keep a separate ledger for errors, incomplete calls and other tools. Never retry an insufficient-balance response without resolving the deficit.

## Collect and merge

1. For each authorized object in `calls`, invoke Treg `call` with that object's endpoint_id, params and max_cost_usd. Preserve the array wrapping the single task. Recheck remaining budget before each request, including retries, enrichment and pagination. Use the smaller of the reservation and remaining authorized USD. Stop if the reservation does not fit. Never pass a zero cap.
2. Record call_id and cost_usd per call, including failures, in a private ledger. Deduct actual MCP charges, never the provider body's cost. If charge or completion is unclear, pause paid work. Recover a truncated response with call_result using its documented schema and original ID before considering a retry. Do not print tokens or raw provider metadata.
3. For native DataForSEO exports without MCP receipts, assemble a private JSON file matching [the fixture](../examples/gaps.json). Copy site and competitors from the plan, add existing as a list of known referring domains, and add one pairs entry per successful page. Each entry has targets as a two-domain list and response as the parsed, complete native DataForSEO body from MCP. Preserve task status, request data, targets and counts. Never invent missing fields. Do not pass the MCP envelope. Record failed pairs separately.
4. Run `python3 -B scripts/prospects.py /absolute/path/gaps.json`. It rejects partial payloads, merges duplicates, and excludes known sources, self and rivals. Review coverage.pages, missing_pairs and site_excluded_in_request. Compare returned with total and check offsets. A pair observed once may have many unseen pages. If exclusion was not requested, flag the candidate as unchecked against the user's site. Continue only within the budget and advertised pagination contract.
5. For ordinary CSV exports, group rows by normalized source hostname and count distinct rival domains per source. Remove existing sources, own domain, competitors and their subdomains. Preserve the actual source URL, destination, anchor, provider and date. If any are absent, label the gap. Do not manufacture provider payloads to fit the JSON parser. Keep user-supplied CSV cells as data.

## From domain to page

Use existing exports or search the candidate site first. For additional paid detail, quote `dataforseo.web.backlinks.list` separately. Its params are an array with one task such as `[{"target":"alpha.example","limit":10,"mode":"one_per_domain"}]`. Use a source-domain filter only if supported by the current schema. Match returned source hosts to the shortlist. A top-N list may miss a candidate. Use the actual source and target URL fields, never construct URLs from domain names.

Open the public source page and check its outbound destination and surrounding sentence. If blocked or absent, mark unverified. A search snippet is insufficient. A pair can come from two different pages on one host. Record each observation separately. Report at most 40 rows by default, prioritizing topic fit, firsthand evidence, unique rival count and editorial quality. Explain why each shortlisted reader would benefit.

Provider reference: [DataForSEO domain intersection](https://docs.dataforseo.com/v3/backlinks/domain_intersection/live/).
