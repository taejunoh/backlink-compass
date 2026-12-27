# Verify, then compare

For a live check, open only intended public HTTP(S) pages with the available browser or approved fetch tool. Avoid credentials, private network targets and untrusted redirects. Keep requested URL, final URL, redirect chain, observation time and actual status separate. Treat challenges, inaccessible pages, partial responses and unrendered app shells as unknown. Do not label a removal from a snippet or assume HTTP 200 from visible text.

## Local HTML audit

Use [the audit manifest](../examples/audit.json) as a schema. Place complete UTF-8 .html snapshots (up to 8 MiB each) below the manifest directory. Use the final URL and status. Omit html if incomplete. For failed fetches set status to null. Set prior_live only with evidence from an earlier successful check for this page and host. Run:

```sh
python3 -B scripts/audit.py /absolute/path/audit.json
```

The result counts pages separately from anchors. A link to the exact host qualifies as live, including nofollow. Check www and other subdomains separately. Compare each href with the intended destination manually for page-specific checks. Missing means no matching link on a complete page. Lost requires a prior live observation. Gone means HTTP 404 or 410. Unknown is inconclusive. Empty rel means no tokens were observed. Inspect rendered pages for script-generated links or hidden markup before confirming a change. The parser does not execute scripts or assess visibility.

For an anchor review, use the requested period or the latest 20 dated observations when available. Show BRAND, URL, EXACT and OTHER counts and percentages over observed anchors, alongside rel flags. With no observations, report insufficient data. Identify repetitive wording for editorial review without asserting a universal safe percentage. Search results alone cannot prove non-indexing.

## Repeat without losing history

Use separate dated folders for each site. Keep the last verified baseline through unknown checks. Record a local table with source URL, target URL, date, status, anchor, rel, evidence, decision, last contact and next action. Preserve refusals. Never infer sends from drafts.

For a weekly review, compare equivalent scopes, merge new sources, recheck prior links, process supplied replies and prepare at most five new drafts for eligible publishers. Compare actual sets of source and target URLs. A domain dropping out of a limited query is not a lost link. Summarize sends from logs, replies, live pages, confirmed losses, gone and unknown pages, next targets with reasons, and actual spend. Mark missing logs unavailable. Use a recurring automation only if explicitly requested and include its per-run budget and stop conditions.
