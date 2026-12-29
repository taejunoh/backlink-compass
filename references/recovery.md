# Recover links to dead pages

A publisher can still link to a page that now returns HTTP 404. Run [source verification](fetch.md) to establish whether the citation still exists, then check the exact destination. Losing a citation, losing an entire source page and finding a dead destination are separate outcomes.

## Inputs

Use a [Search Console import](gsc.md), the JSON report from audit.py or verify_links.py, or a reviewed list like this.

```json
{"site":"studio.example","targets":["https://studio.example/old-checklist"]}
```

If a source list lacks known destinations, first inspect the outbound links with verify_links.py. A top-linked-pages export alone can identify dead pages but cannot prove that any specific publisher currently links to them. Keep source URLs when present. Split different target hosts into separate jobs.

## Check destinations

For an offline review, pass a JSON object mapping destination URLs to observed HTTP status codes, like [the example](../examples/statuses.json). For live checks, review all URLs first. Use only intended public content and exclude sensitive URLs, private routes and actions such as logout or unsubscribe.

```sh
python3 -B scripts/reclaim.py import.json --statuses saved-statuses.json
python3 -B scripts/reclaim.py check-001/report.json --live > destinations.json
```

Live checks issue GET requests for up to 100 unique destinations. They inspect response headers and do not download page bodies for analysis. The checker strips fragments, preserves query strings and uses the [public request guard](fetch.md). It follows up to four same-host redirects, stops at a host change and rejects HTTPS downgrades. Requests reveal the caller's IP and requested path. No changes are made to any website.

## Decide what to fix

- **broken** — HTTP 404 or 410. Review high-impact pages first by distinct known referring pages. Open the referring content, establish the original purpose and confirm the response. If content disappeared accidentally, restore it. When the same material has moved, propose a permanent redirect to the relevant replacement and update internal links. When there is no suitable replacement, retain the correct error status. Never send every old URL to the homepage.
- **redirected** — a same-host chain ended with HTTP 200. Review relevance, shorten avoidable chains and consider a direct citation.
- **external_redirect** — validate the new host separately. The checker did not follow it.
- **reachable** — HTTP 200 alone cannot rule out a soft 404, a login wall or unrelated content.
- **unknown** — recheck access failures, rate limits, loops, incomplete observations and unexpected statuses.

Propose a repair plan with source, target, status, evidence, owner and next check. Do not publish changes or contact a publisher. After an approved repair, check both ends again. See [Google's guidance on missing pages](https://developers.google.com/search/docs/crawling-indexing/troubleshoot-crawling-errors).
