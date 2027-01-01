<h1 align="center">Backlink Compass</h1>

<p align="center"><strong>Find unlinked mentions and broken backlink destinations</strong><br>
Give Codex or Claude Code one domain to check backlinks, brand mentions and competing resources.<br>No Treg account or API key required.</p>

<p align="center">
  <a href="#install"><img src="assets/install.svg" alt="Install" height="40"></a>
  <a href="#demo"><img src="assets/demo.svg" alt="Try demo" height="40"></a>
  <a href="#usage"><img src="assets/guide.svg" alt="Documentation" height="40"></a>
</p>
<p align="center">
  <a href="#install"><img src="https://img.shields.io/badge/python-3.10%2B-326893" alt="Python 3.10+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-556177" alt="MIT license"></a>
</p>

<p align="center"><a href="#agent-support">Compare agent support</a> · <a href="#privacy-and-limits">Privacy and limits</a></p>

## Start with a domain

After installation, replace the example domain with yours.

| Agent | Example |
| --- | --- |
| Codex | `$backlink-compass example.com` |
| Claude Code | `/backlink-compass example.com` |

Your agent searches public pages, verifies the evidence and returns a prioritized report in your language. The same short prompt works in English and Korean. With Backlink Compass already selected, enter just the domain.

## Demo

Run these commands from the checkout with Python 3.10 or later. The fictional files stay local. The demo creates a temporary project, reads a Search Console CSV, checks destinations against saved HTTP responses, scans mentions and compares two sitemaps.

| Check | What to look for in the report |
| --- | --- |
| Search Console import | Three source pages, two known pairs and one unknown destination |
| Recovery | A 404 at /old-checklist with one known referring page |
| Brand mentions | One unlinked mention, one linked mention and one inconclusive check |
| Sitemap comparison | Two paths unique to the competitor inventory |

```sh
DEMO="$(mktemp -d)"
python3 -B scripts/project.py "$DEMO/studio" init examples/profile.json
python3 -B scripts/gsc.py --site studio.example examples/gsc.csv > "$DEMO/links.json"
python3 -B scripts/reclaim.py "$DEMO/links.json" --statuses examples/statuses.json > "$DEMO/targets.json"
python3 -B scripts/mentions.py examples/mentions.json > "$DEMO/mentions.json"
python3 -B scripts/sitemaps.py examples/sitemap-rival.xml --own examples/sitemap-own.xml > "$DEMO/map.json"
python3 -B scripts/weekly_report.py "$DEMO/studio" --gsc "$DEMO/links.json" \
  --recovery "$DEMO/targets.json" --mentions "$DEMO/mentions.json" --sitemap "$DEMO/map.json"
cat "$DEMO"/studio/runs/*/report.md
```

### Review existing citations

Which publishers already cite two or more of your competitors? In the bundled example, three searches produce two candidates after removing known sources.

| Publisher | Competitors cited | Next check |
| --- | ---: | --- |
| journal.example | 3 | Find the specific pages and read the citations |
| tools.example | 2 | Check whether the resource fits the audience |

From the extracted repository, run these offline commands with Python 3.10 or later. No packages, API credentials or network access are needed.

```sh
python3 -B scripts/prospects.py examples/gaps.json
python3 -B scripts/audit.py examples/audit.json
```

The second example checks a different fictional website. Five saved page observations produce one live, one lost, one missing, one gone and one unknown. The live page has two matching anchors. The unavailable page stays unknown, even though it previously linked to the site.

### Try the weekly workflow

Run this from the repository root on macOS or Linux. The demo uses a fresh temporary directory and fictional evidence. It makes no network calls.

```sh
PROJECT="$(mktemp -d)/studio"
python3 -B scripts/project.py "$PROJECT" init examples/profile.json
python3 -B scripts/weekly_report.py "$PROJECT" --date 2026-01-07 \
  --gaps examples/gaps.json --evidence examples/evidence.json
python3 -B scripts/outreach_tracker.py "$PROJECT" record journal.example draft --date 2026-01-08
python3 -B scripts/weekly_report.py "$PROJECT" --date 2026-01-14 \
  --gaps examples/gaps.json --evidence examples/evidence.json
cat "$PROJECT/runs/2026-01-14/report.md"
```

The first report recommends journal.example. The second finds zero new publishers, counts one draft and zero sends, and excludes the pending draft from fresh suggestions. Both reports and the machine-readable snapshots remain in the project.

### Track a directory listing

Use one private project folder per product. This offline example records a submission receipt and a later public listing. It never submits a form or sends an email.

```sh
PROJECT="$(mktemp -d)"
python3 -B scripts/outreach_tracker.py "$PROJECT" directory catalog.example pending --date 2026-01-09
python3 -B scripts/outreach_tracker.py "$PROJECT" directory catalog.example published \
  --date 2026-01-11 --url https://catalog.example/apps/studio --rel "noopener nofollow"
python3 -B scripts/outreach_tracker.py "$PROJECT" directories
```

The last command prints both observations in order. For ongoing tracking, reuse a persistent private folder and check its history before submitting again.

| Status | When to record it |
| --- | --- |
| `unknown` | You attempted a submission but cannot confirm receipt. Check the directory before retrying. |
| `pending` | The directory confirmed receipt and the listing is awaiting review. |
| `published` | You verified a public listing. Supply its HTTPS URL and record the website link’s `rel` values if checked. |

All three statuses exclude that domain from new prospects for this product. Email counts stay unchanged. A public listing can still lack a backlink. Omit `--rel` when link evidence is unavailable, or use `--rel ""` when you checked the link and found no tokens. Keep private review and management URLs out of the [directory history](references/history.md#track-directory-submissions-separately).

## Install

Use Python 3.10 or later. Check the interpreter in the agent’s shell with `python3 --version`. If the system Python is older, use a versioned executable such as `python3.11` for all examples.

On macOS or Linux, clone the repository into a permanent location. If you already have a copy, skip this step and open its root directory.

```sh
git clone https://github.com/taejunoh/backlink-compass.git
cd backlink-compass
```

Link the same checkout to one or both agents. Keep the repository in place. Existing files and symlinks are preserved.

```sh
link_backlink_compass() {
  mkdir -p "$1" &&
    python3 -c 'import os, sys; os.symlink(os.getcwd(), sys.argv[1], target_is_directory=True)' "$1/backlink-compass"
}

# Run the line for each agent you use.
link_backlink_compass "${CODEX_HOME:-$HOME/.codex}/skills"
link_backlink_compass "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"
```

Start a fresh local session in the project. Try `/backlink-compass yourdomain.com` in Claude Code or `$backlink-compass yourdomain.com` in Codex. For a local trial use `$backlink-compass Run the free demo offline`.

Backlink Compass is an independent project. Only optional provider research uses [Treg](https://treg.to). For that route, reuse an authenticated Treg MCP connection named `treg`. If absent, connect `https://treg.to/mcp/` in Codex's MCP settings and sign in. The skill never needs a token in a prompt. Saved exports also work without a connector.

## Usage

**Full free investigation**

> `$backlink-compass example.com`

The agent identifies the brand, searches for citations and suggests competitors. The [automatic workflow](references/automatic.md) runs every applicable check. Attach a Search Console Links CSV if you have one. Missing inputs are listed in the report and other checks continue.

| Check | What you get |
| --- | --- |
| Search Console | English and Korean CSV imports, known pairs and historical incoming link counts |
| Current links | Direct links, anchors and unavailable sources separated from confirmed losses |
| Recovery | Broken destinations ranked by impact, with original and current targets compared on the first run |
| Brand mentions | Verified static mentions, including common Korean particles and English possessives, hyphens and regular plurals |
| Competitor sitemaps | Same-host discovery via robots.txt and sitemap.xml, sample differences and explicit coverage limits |
| Free tools and content | Ranked ideas with evidence URLs, inputs, outputs, estimated effort, citation value and a test |

The agent prepares the discovery file for the Python runner. Search availability and agent usage costs depend on your environment. The runner uses the Python standard library and saves a private Markdown report, JSON evidence and reusable HTML snapshots. The automatic sample checks up to 20 source pages, 20 destinations and three competitors. Parameterized URLs and common action paths are excluded from the automatic page sample. Request a specific stage to narrow the scope.

### Read the coverage table

Each English or Korean report includes one row for each of the six checks above. A missing Search Console export can leave the CSV check **skipped** while the public checks continue. A **partial** result explains which evidence was unavailable or excluded. Check that reason before interpreting a zero count.

The verifier compares each row’s counts and status with `research.json`. Missing or duplicate rows and mismatched values fail verification. If an older report lacks coverage data, keep the original and run a fresh investigation in a new folder.

### From evidence to action

The six coverage rows remain comparable with earlier reports. The following sections use those observations to explain what to investigate next.

| Question | What the report shows |
| --- | --- |
| Who cites competitors? | Source pages that link to one or multiple distinct competitors, including pages that never mention you. Check the cited page, anchor, placement and observed rel values. |
| Where could I submit? | A public submission link, fee language, login and closure signals, and stated link policy when visible. Unknown terms require review. |
| Which leads come first? | A page-level score with additive reasons. Existing links, prior exclusions and paid-only or closed routes stay out of the ranking. |
| What could earn a citation? | Relevant research, comparison or guide formats yield asset ideas with inputs, expected output, effort and an acceptance check. Potential AI sources are hypotheses. No AI answer engine is queried. |
| Could the landing page be indexed? | HTTP outcome, static body text, HTML canonical, meta and header noindex, and an approximate robots.txt check. A host-changing redirect is recorded separately. The requested homepage is checked independently when no direct destination was sampled and budget remains. |
| Is the brand match reliable? | CamelCase spacing variants, multilingual names, confirmed GitHub owner/repository names and ambiguity flags. Short ASCII matches and explicitly ambiguous names need review before outreach. |
| Did a listing change? | The current project's published listing URLs enter the bounded source sample. Compare links, rel attributes, missing pages and inaccessible sources without treating an unknown response as a loss. |
| What changed over time? | For each of 7, 14 and 30 days the closest sufficiently old saved audit supplies matching source URLs. Check the actual elapsed days and sample size. No prior audit means no trend. |
| Which listings might transfer? | Only explicitly selected peer projects contribute public listing candidates. The report looks for a verified peer link and matching keywords from the receiving profile. No other projects are scanned. |

For example, ask the agent to recheck a named project and compare its listings with one other named project. Set the receiving project's keywords first. The CLI equivalent uses a reviewed discovery file from the [runbook](references/automatic.md).

```sh
python3 -B scripts/research.py "$HOST" --live --language en \
  --project "$PROJECT" --peer-project "$OTHER_PROJECT" \
  --discovery "$WORK/discovery.json" --output "$WORK/results"
# Optional: retain a dated audit when sources were checked.
python3 -B scripts/weekly_report.py "$PROJECT" --audit "$WORK/results/checks/report.json"
```

A one-off check never writes to project history. Rechecking an existing listing does not submit it again. The score describes the public sample only. It cannot establish traffic, authority, acceptance or ranking gains.

### How the automatic sample works

- **Destinations** are ranked before the 20-URL cap. The larger of the incoming link count from Search Console and the number of distinct known source pages determines priority. Current confirmations break ties. Repeated anchors on one page count once. The JSON lists excluded URLs. Destination checks are spaced by at least one second per host. HTTP 429 stops further destination probes on that host for this run.
- **Hostnames** retain separate evidence for the requested host and its www counterpart. A link to either can enter the recovery sample. The runner checks the observed URL on its own host and stops at host-changing redirects. Use the exact host for Search Console imports and history. A related hostname alone cannot prove shared ownership.
- **Competitors** are filtered before applying the three-site limit. The first valid host in each overlapping scope is retained. Invalid, redundant and excess entries appear in the coverage notes.
- **Ideas** combine reviewed briefs, search leads and sitemap comparisons. The report prioritizes page evidence and labels URL-based guesses. It shows the first ten distinct suggestions. The JSON keeps the full merged list.
- **Reports** show each destination once per source and preserve individual anchors in the JSON. English and Korean status labels distinguish unknown checks from link loss. Korean matching includes compound particles such as 와는 and 만으로도.

Empty inventories produce no path comparison. When only competitor pages are available, ideas remain hypotheses. Verify the content before building a resource. Search results and static HTML can miss links rendered by JavaScript.

**Optional competitor data**

> $backlink-compass Compare studio.example with alpha.example, beta.example and gamma.example. Quote the first 100 shared domains per pair through Treg. Do not spend anything.

Replace the fictional domains for a live run. Codex checks the catalog and calculates an upper bound before sending requests. Pairwise searches find publishers shared by any two rivals. The first page may cover only a fraction of the results.

**Review evidence**

> $backlink-compass Use my saved competitor exports. Find five relevant source pages, show what each cites and identify a gap in my guide. Draft one pitch for the strongest verified match.

**Save a private project**

> $backlink-compass Save my site, competitors and target pages in a new private project. Import my Treg receipts, rank candidates with reasons and skip publishers already contacted.

**Review changes**

> $backlink-compass Compare this week's snapshots with the previous verified links. Separate confirmed losses from access failures and flag changed anchors.

| Guide | What it covers |
| --- | --- |
| [Private projects](references/projects.md) | Site profiles, historical snapshots and weekly Markdown reports |
| [Candidate scoring](references/scoring.md) | CSV imports, evidence, exclusions and a 100-point rubric |
| [Public URL checks](references/fetch.md) | Explicit live mode, redirects and offline replays |
| [Contact history and comparisons](references/history.md) | Directory submissions, duplicate suppression, opt-outs and exact link changes |
| [Search Console CSV](references/gsc.md) | English and Korean link exports, source manifests and known publishers |
| [Destination recovery](references/recovery.md) | HTTP checks, dead pages and redirect review |
| [Unlinked mentions](references/mentions.md) | Brand queries, aliases, snippets and page verification |
| [Sitemap analysis](references/sitemaps.md) | Local or public XML, gzip, child sitemaps and path differences |
| [Optional Treg workflow](references/treg.md) | Pricing, per-call limits, response format and coverage |
| [Editorial workflow](references/editorial.md) | Content gaps, video evidence, pitches, articles and replies |
| [Verification and reporting](references/review.md) | HTML snapshots, anchor text and weekly checks |

## Agent support

| Agent | How to start | Skill discovery | Task completion |
| --- | --- | --- | --- |
| <img src="assets/agents/codex.svg" width="22" height="22" align="absmiddle" alt="Codex logo"> Codex | `$backlink-compass` | Passed | Offline demo and English/Korean domain runs passed |
| <img src="assets/agents/claude.svg" width="22" height="22" align="absmiddle" alt="Claude logo"> Claude Code | `/backlink-compass` | Passed | English/Korean live runner with reviewed inputs passed |

On 2026-12-27, Codex CLI 0.154.0 on macOS listed the skill through `skills/list` in a clean Codex home. An independent agent exercised the offline workflow from the skill file. Linux skill installation remains **Untested**.

### Public web checks without Treg

For the six-site comparison on macOS, Codex CLI 0.154.0 and Claude Code 2.1.354 each ran the live Python workflow in English and Korean. Both agents used the same reviewed public source lists, with fresh network requests for every combination. This checks repeatability across 24 reports. It does not establish automatic discovery quality, universal directory access, or full backlink coverage. No private Search Console exports or paid backlink APIs were used. The 7/14/30-day change tests use synthetic history.

A separate domain-only trial found two comparison pages citing both sampled rivals without a link to the target. One page showed a submission route with unknown fees. The report kept it in manual review. Search coverage, agent permissions and HTTP responses can change.

Fresh domain-only checks in English and Korean exercised the automatic workflow on www.djangoproject.com and fastapi.tiangolo.com. The English run confirmed links on five of eight sources. The Korean run confirmed four of eight. Rate-limited destinations and incomplete source pages remained inconclusive. Search results, availability and page contents vary.

In earlier independent Codex runs with only a domain, the English check of docs.python.org found direct backlinks on four of eight sampled pages. The Korean check of www.djangoproject.com found four of nine and flagged three unlinked mentions for manual review. No Search Console file or Treg account was used in either initial run. These samples change over time.

Live English and Korean runs checked the [English](https://docs.djangoproject.com/en/5.2/intro/install/) and [Korean](https://docs.djangoproject.com/ko/5.2/intro/install/) Django installation guides. Both linked to the Python downloads page, which returned HTTP 200. A separate [Korean MDN page](https://developer.mozilla.org/ko/docs/Learn_web_development/Extensions/Server-side/Django/Introduction) matched 장고 in 장고는. An HTTP 403 from another source remained inconclusive.

On 2026-12-28, the verifier found two links from Django documentation to the same Python download page. The destination returned HTTP 200. The [Django install guide](https://docs.djangoproject.com/en/5.2/intro/install/) also mentioned PostgreSQL without a direct link to postgresql.org in the checked HTML. The [Python documentation sitemap](https://docs.python.org/sitemap.xml) returned seven URLs. Public HTTP test routes exercised 404, 410 and redirect handling. These observations can change.

CSV tests used synthetic English and Korean tables plus a manually assembled table of the observed public links. An account-native Search Console download remains **Untested**. The importer does not log in to Google.

### Optional Treg integration check

On 2026-12-27, two approved SE Ranking requests through Treg MCP returned six backlink rows from three source hosts for moz.com and ahrefs.com. The importer found no shared host in this small sample. The weekly report recorded $0.001074 in MCP charges. Five unique public source pages were checked separately. One page contained matching links and four checks were inconclusive. No email was sent.

The DataForSEO intersection endpoint returned HTTP 402 before execution due to insufficient prepaid credit. Its successful response path is covered by offline fixtures. Live success on that endpoint remains **Untested**. Prices and results can change.

## Privacy and limits

- Codex uses Treg only for approved provider queries. The source, destination, mention and sitemap tools require `--live` for network access. Public checks share your IP address and requested URLs with those sites. Reports, HTML snapshots and the SQLite outreach and directory history stay local. No background jobs are installed.
- Optional provider requests share targets with the selected provider. Keep real exports, contact notes and HTML snapshots in a private working directory outside this repository.
- For optional paid calls, set a total budget. The planner prints no call arguments if a batch exceeds it. Only actual MCP charges settle a live run. Revisiting pages or collecting new results may require more calls.
- A candidate is a lead until the citing page is checked. Saved HTML cannot establish visibility, indexing or ranking impact. The standalone audit matches exact hostnames. Automatic research records alternate links separately in the audit section of research.json.
- The skill drafts messages for review. It does not send email, place links or negotiate exchanges.

## Development

Use the [release checklist](references/release-checks.md) for fresh English and Korean domain runs. The offline suite uses simulated discovery and public responses. The automatic report reconciles collected, duplicate, excluded, capped, processed and reported items for all six checks. A separate [CSV fixture tool](references/gsc.md) validates a private export locally and writes a synthetic regression sample. Never commit raw exports.

The [bilingual idea cases](examples/idea-quality.json) check obvious topic conflicts, template engines, technical data tutorials and incomplete briefs. Passing the examples does not establish relevance across industries. Review the underlying pages before acting.

```sh
python3 -B -m unittest discover -s tests -v
```

The offline tests run both languages with missing exports, blocked sitemaps and no paid provider. They deliberately remove, duplicate, truncate and alter coverage rows to check that verification fails. Directory tests cover duplicate entries, status reversals, opt-outs, private URL rejection and isolation between products. Other tests cover price ceilings, pair coverage, sample limits, malformed responses, local file boundaries, anchor parsing, page states, MCP imports and multi-week comparisons.

Use fictional fixtures in contributions. [Design references](references/sources.md) explain the origins of the workflow.

## License

[MIT](LICENSE) · Agent logos from [Lobe Icons](https://github.com/lobehub/lobe-icons) ([MIT](assets/agents/LICENSE)).
