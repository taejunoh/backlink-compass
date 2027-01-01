# Compare links and track manual outreach

## Compare two audits

Run from the skill directory. Supply JSON reports printed by the audit or verification command. Replace the paths with private files for the same site. Save each result under a fresh name.

```sh
python3 -B scripts/compare_snapshots.py current-audit.json --previous previous-comparison.json
```

For the first run, omit `--previous`. Each currently observed source URL and destination href pair appears under `new`. This means first observed in the supplied evidence, without implying a publication date. On subsequent runs pass the last comparison result, including its baseline. An earlier audit also works if the comparison history is unavailable.

- `new`, `lost` and `changed` contain source URL, destination href and anchor/rel observations before and after. A page can retain one link and lose another. Changes to the target URL count as one removal and one addition. The order of links or rel tokens is irrelevant.
- `gone` lists 404/410 pages. `unknown` lists inconclusive checks. `omitted` lists baseline pages absent from the current check. None of these statuses implies a confirmed link removal.
- `baseline` carries the last conclusive evidence through omitted or unknown checks. Use the current audit for current page totals, as some baseline entries may be older.

Keep the source and target URLs stable across runs. Different query strings or fragments identify different URLs.

## Keep one outreach history per project

Use an existing private project directory as `$PROJECT`. The tracker creates `outreach.sqlite3` there on first use. It stores normalized domains, milestones and dates. No email body, address or credentials are needed. The tracker cannot send anything.

```sh
python3 -B scripts/outreach_tracker.py "$PROJECT" record journal.example draft --date 2026-01-01
python3 -B scripts/outreach_tracker.py "$PROJECT" record journal.example sent --date 2026-01-03
python3 -B scripts/outreach_tracker.py "$PROJECT" record journal.example replied --date 2026-01-05
python3 -B scripts/outreach_tracker.py "$PROJECT" record other.example opt_out --date 2026-01-06
python3 -B scripts/outreach_tracker.py "$PROJECT" list
python3 -B scripts/outreach_tracker.py "$PROJECT" summary 2026-01-01 2026-01-07
```

Use the publisher's canonical domain, consistent across runs. Case, a trailing dot and a leading www are normalized. Other subdomains stay distinct. Before drafting, check the existing log and the publisher's opt-out scope. Skip every domain already represented, including pending drafts. Save a draft event once the user wants to track it. Log a send or first reply only from confirmed evidence. A historical send may be recorded without a draft. A reply requires a recorded send. An opt-out permanently suppresses that domain within the project and can be recorded at any time.

Each milestone can be logged once per domain. The inclusive date summary counts publishers reaching each milestone, not messages in a thread. Treat `recorded: false` as missing data. With a partial ledger, label results as recorded activity only.

## Track directory submissions separately

Use one private project directory per product. Check both `list` and `directories` before planning a submission. The commands below only record evidence that you already have. No form, network or email is involved.

```sh
python3 -B scripts/outreach_tracker.py "$PROJECT" directory catalog.example unknown --date 2026-01-08
python3 -B scripts/outreach_tracker.py "$PROJECT" directory catalog.example pending --date 2026-01-09
python3 -B scripts/outreach_tracker.py "$PROJECT" directory catalog.example published \
  --date 2026-01-11 --url https://catalog.example/apps/studio --rel "noopener nofollow"
python3 -B scripts/outreach_tracker.py "$PROJECT" directories
```

| Observation | Evidence to record |
| --- | --- |
| `unknown` | An attempt with no clear result. Check for an existing listing before considering a retry. |
| `pending` | Confirmed receipt awaiting public review. Leave private review links out. |
| `published` | A verified public HTTPS listing on the named directory. Record a public path only, without query strings, fragments, credentials or private management links. |

Start at the first status you can confirm. The tracker saves dated observations in the same SQLite database and rejects duplicates, backdated updates and status reversals. All three statuses suppress fresh prospects for that publisher within the same project. Directory observations do not increase outreach email counts. Existing opt-outs also apply.

For a published listing, copy the observed website anchor's `rel` tokens into `--rel`. Use `--rel ""` for a checked website link without tokens. Omit the option when link evidence is unavailable. JSON shows an empty array for the former and `null` for the latter. A changed URL or changed link evidence can be recorded as another dated observation. The last recorded publication is historical evidence. Use the audit comparison above to monitor current link availability.
