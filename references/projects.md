# Run a private project

Execute from the installed skill directory. Keep the project directory outside the skill, Git, and cloud sync. Each project covers one exact site host and one fixed set of rivals. Each finalized report occupies one date. Run the standalone import, scoring and audit commands to preview work before finalizing. Serialize writes for the same project.

## Set up once

Use a new directory under a private parent. Build a profile like [the example](../examples/profile.json) using known site information. The minimum is site and competitors (1–10 distinct, non-overlapping domains). Keep a leading www for exact link verification. Add existing referring domains, keywords, brand, audience, language, best pages and resources. Never put credentials in the profile. Reuse the same directory on subsequent runs.

```sh
python3 -B scripts/project.py "$PROJECT" init profile.json
python3 -B scripts/project.py "$PROJECT" show
```

The project stores config.json, a runs directory and an optional outreach.sqlite3. Update mutable profile details in config.json before the next check. Previous runs retain their profile. Start a new directory if the site or competitor set changes. Carry forward applicable opt-outs across projects before drafting.

## Collect and check

1. Follow the [Treg guide](treg.md) for approved live research. Save one structuredContent object per receipt outside the repository. Use [CSV exports](scoring.md) or native saved intersections instead when appropriate.
2. Use [scoring](scoring.md) to review evidence. A provider record alone cannot qualify a pitch. Supply one review per publisher as in [the sample](../examples/evidence.json).
3. For the first check, create a manifest of agreed source URLs per [live verification](fetch.md). Later, generate the manifest from saved history with the command below. Review the list, add newly published URLs and split batches over 100. Only run the second command for authorized live checks. If split, combine the pages of the same site into one audit before finalizing. Save separate manifests for different hosts.

```sh
python3 -B scripts/project.py "$PROJECT" recheck > sources-next.json
python3 -B scripts/verify_links.py sources-next.json --live --output check-next
```

4. Update [outreach milestones](history.md) only with actual evidence. To avoid drafting duplicates, check the ledger and the most recent live observations before drafting. Log each new draft when tracking is requested. Suppression covers recorded publishers and their subdomains. Keep pending work distinct from actual sends.

## Finalize the week

```sh
python3 -B scripts/weekly_report.py "$PROJECT" --mcp receipt-a.json receipt-b.json \
  --evidence reviews.json --audit check-next/report.json
```

Choose at most one source: --mcp with new response files, --gaps with a native [pair bundle](../examples/gaps.json), or --csv with one or more normalized files. Omit --evidence without a candidate sample. Omit --audit when no checks ran. Audit-only and outreach-only reviews are supported. Use --date YYYY-MM-DD to set the period end, defaulting to the local day. The CLI prints the path to runs/YYYY-MM-DD/report.md. Its sibling run.json retains scores, observed source links, charge receipts, the cumulative domain set, and the most recent conclusive audit baseline.

The seven-day window applies to recorded outreach milestones. Sample coverage and charges apply to the submitted batch. Link changes compare the current checks with the last conclusive observations. An inaccessible page does not erase the last known link. A new candidate means first seen in this project. A missing candidate from a limited sample never counts as a removed link. Review the report with the user and flag partial coverage. No scheduler is installed.
