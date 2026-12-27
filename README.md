<h1 align="center">Backlink Compass</h1>

<p align="center"><strong>Find the pages that cite your competitors</strong><br>
A Codex skill for researching backlink opportunities with Treg MCP, drafting pitches and verifying earned links.</p>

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

## Demo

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

## Install

On macOS or Linux, clone the repository into a permanent location. If you already have a copy, skip this step and open its root directory.

```sh
git clone https://github.com/taejunoh/backlink-compass.git
cd backlink-compass
```

Link the skill to Codex. Keep the repository in place. This step preserves any existing file or symlink at the destination.

```sh
skills="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$skills" &&
  python3 -c 'import os, sys; os.symlink(os.getcwd(), sys.argv[1], target_is_directory=True)' "$skills/backlink-compass"
```

Start a new Codex session and try the offline demo.

> $backlink-compass Run both bundled demos offline. Explain which publisher to check first and which page we cannot classify.

Backlink Compass is an independent project. For live research, reuse an authenticated [Treg](https://treg.to) MCP connection named `treg`. If absent, connect `https://treg.to/mcp/` in Codex's MCP settings and sign in. The skill never needs a token in a prompt. Saved exports also work without a connector.

## Usage

**Plan an investigation**

> $backlink-compass Compare studio.example with alpha.example, beta.example and gamma.example. Quote the first 100 shared domains per pair. Do not spend anything.

Replace the fictional domains for a live run. Codex checks the catalog and calculates an upper bound before sending requests. Pairwise searches find publishers shared by any two rivals. The first page may cover only a fraction of the results.

**Review evidence**

> $backlink-compass Use my saved competitor exports. Find five relevant source pages, show what each cites and identify a gap in my guide. Draft one pitch for the strongest verified match.

**Review changes**

> $backlink-compass Compare this week's snapshots with the previous verified links. Separate confirmed losses from access failures and flag changed anchors.

| Guide | What it covers |
| --- | --- |
| [Treg workflow](references/treg.md) | Pricing, per-call limits, response format and coverage |
| [Editorial workflow](references/editorial.md) | Content gaps, video evidence, pitches, articles and replies |
| [Verification and reporting](references/review.md) | HTML snapshots, anchor text and weekly checks |

## Agent support

| Agent | How to start | Skill discovery | Task completion |
| --- | --- | --- | --- |
| <img src="assets/agents/codex.svg" width="22" height="22" align="absmiddle" alt="Codex logo"> Codex | `$backlink-compass` | Passed | Offline demo passed |

On 2026-12-27, Codex CLI 0.154.0 on macOS listed the skill through `skills/list` in a clean Codex home. An independent agent exercised the offline workflow from the skill file. Live paid execution and Linux installation are **Untested**. Treg catalog metadata was checked separately.

## Privacy and limits

- Codex calls Treg MCP for approved live queries. The bundled Python commands run locally and print JSON. No background jobs are installed.
- A live request shares target domains or public URLs with services that process it. Keep real exports, contact notes and HTML snapshots in a private working directory outside this repository.
- Set a total budget. The planner prints no call arguments if a batch exceeds it. Only actual MCP charges settle a live run. Revisiting pages or collecting new results may require more calls.
- A candidate is a lead until the citing page is checked. Saved HTML cannot establish visibility, indexing or ranking impact. The audit matches exact hostnames, including a leading www.
- The skill drafts messages for review. It does not send email, place links or negotiate exchanges.

## Development

```sh
python3 -B -m unittest discover -s tests -v
```

Tests cover price ceilings, pair coverage, duplicate sources, malformed responses, local file boundaries, anchor parsing and page states. Use fictional fixtures in contributions. [Design references](references/sources.md) explain the origins of the workflow.

## License

[MIT](LICENSE) · Agent logos from [Lobe Icons](https://github.com/lobehub/lobe-icons) ([MIT](assets/agents/LICENSE)).
