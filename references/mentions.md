# Find unlinked brand mentions without a paid provider

Start with a public brand name and its website. The script prepares queries and checks evidence. Codex uses ordinary web search for discovery, or the user can provide a list of URLs. No Treg connection or search API key is needed.

## Find candidate pages

```sh
python3 -B scripts/mentions.py examples/mentions.json --queries-only
```

Use a private JSON manifest for your own brand. Only site and brand are required to generate queries. Include explicit aliases for abbreviations, translations and spelling variants, and domains for other official sites. A leading www is normalized. Each root includes its subdomains.

```json
{
  "site": "studio.example",
  "brand": "Studio Kit",
  "aliases": ["StudioKit"],
  "domains": ["studio-app.example"],
  "pages": [{"url": "https://journal.example/design"}]
}
```

For an authorized public search, run the generated queries with Codex web search. Check promising results for the right product, language and audience. Populate pages with distinct external article URLs, excluding sensitive links and credentials. If search is unavailable, use public source URLs from exports. Search snippets are leads only. The query command never submits anything.

## Verify

Offline demo with [saved HTML](../examples/mentions.json):

```sh
python3 -B scripts/mentions.py examples/mentions.json
```

One source mentions the brand without linking, one links to its documentation and one is inaccessible. Local rows need a status of 200 and an html path relative to the manifest for a conclusive check. Use only complete UTF-8 HTML from a known response.

For approved web checks, replace the fictional values and pick a new private output directory. Live mode ignores supplied HTML and status codes, and uses the [public fetch guard](fetch.md). Review URLs before fetching. Up to 100 pages per run.

```sh
python3 -B scripts/mentions.py candidates.json --live --output mentions-01
python3 -B scripts/mentions.py mentions-01/replay.json
```

The live directory contains report.json, a replay manifest and available snapshots. Replay uses only the saved files. Do not open untrusted markup as executable content.

## Interpret results

- **unlinked** means a whole brand phrase or alias appeared in static text, with no direct HTML link to an owned host anywhere on the page. Review the snippet and final URL before considering a pitch.
- **linked** includes nofollow links and links elsewhere on the same page.
- **absent** means no phrase matched readable static text. **own** marks a first-party URL, including redirects. **unknown** covers failed requests, likely challenges and incomplete snapshots.

Text matching ignores case and collapses whitespace. It accepts internal spaces or hyphens, English possessives and common regular plural forms (Studio Kits, Tool Boxes, Test Libraries). Common Korean particles and combinations can follow the complete name, as in 스튜디오 키트를, 스튜디오 키트와는 and Studio Kit만으로도. The match excludes the particle and requires a word boundary after it. Longer compounds still need explicit aliases. These rules are heuristics. Review matches for ambiguous plurals and other products with similar names.

The scanner skips common hidden elements but cannot evaluate external CSS, JavaScript, tracking redirects, paywalls or ambiguous brand names. Use additional aliases for inflected names. Inspect rendered pages and verify the product identity before acting. Check [prior outreach and opt-outs](history.md), group opportunities by publisher and draft only for editorially useful additions. Never infer a missing link from a blocked page.
