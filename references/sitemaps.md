# Compare sitemap inventories

Discover the publisher's declared sitemap from its public robots.txt or use a supplied file. A sitemap lists candidate URLs. It cannot prove indexing, ranking, traffic, backlinks or an editorial gap. Treat section and path differences as research leads. Confirm the actual purpose and quality of comparable pages before recommending new content.

```sh
python3 -B scripts/sitemaps.py examples/sitemap-rival.xml --own examples/sitemap-own.xml
python3 -B scripts/sitemaps.py https://docs.python.org/sitemap.xml --live --max-files 2 --max-urls 100
```

The first example finds two sections, templates and tools, absent from the supplied own-site inventory. The second reads a [publicly declared sitemap](https://docs.python.org/robots.txt) over the network. Run it only when authorized. No API credentials are needed.

- Each side accepts a local UTF-8 sitemap or an HTTP(S) sitemap with explicit `--live`. Omit `--own` to inventory a single host. This command fetches sitemap files only, never the listed content pages. Honor publisher access policies. Network requests disclose the requested URLs and the caller's IP.
- Each side has a separate budget of five files and 5,000 distinct URLs by default. Set `--max-files` from 1 to 20 and `--max-urls` from 1 to 50,000. Each file must fit 4 MiB both on the wire and after gzip decompression. XML nesting, element count and redirects are limited. Oversized inputs fail or appear as skipped child files. Do not infer whole-site coverage from a capped sample.
- Live redirects and child sitemaps must stay on the original exact host. HTTPS downgrades, nonstandard ports and nonpublic DNS answers are blocked. For local indexes, place child files next to the root using the URL basenames ending in .xml or .xml.gz. The first valid location determines the local host. Symlinks and external hosts are skipped. Avoid basename collisions. Use separate runs for other hosts.
- Review files, skipped counts and partial flags on **both** sides. Empty or incomplete inventories may exaggerate differences. Sections count distinct paths by first segment. Comparisons preserve path case and trailing slashes and omit query strings. Full observed URLs are retained in the private JSON output.

## Interpret resource ideas

Use `--language ko` for Korean briefs. English is the default. A comparison requires at least one URL on each side. An unavailable comparison returns no differences or ideas. A partial comparison describes only the collected samples. A single inventory cannot establish a gap.

Review up to ten ideas. The script decodes English and Korean URL labels and groups alternate spellings by format and topic. It gives tools and reusable templates first review, followed by research, comparisons and guides. Ties sort by topic. The order reflects editorial preference, with no traffic or backlink estimates. Each proposal includes the observed source URL, inputs, an output, an effort estimate, why someone might cite it and a test. For example, the demo proposes a color contrast checker and a worksheet.

Open the leading examples, check for equivalents on the target site and revise the brief using the actual content. Path labels can be ambiguous. Different languages and synonyms can hide an equivalent page. For search-only ideas or incomplete inventories, label the idea tentative and state which evidence is missing.

## Check idea quality

The automatic report separates page briefs from path hypotheses. Codex should open the source, describe the audience's task and check for an equivalent on the target site. A brief needs a source URL, title, input, output, effort, citation value and a test. Missing fields, common placeholders and repeated inputs, outputs or tests disqualify the brief from page-level priority. The same URL can still support a weaker path hypothesis. Field validation alone cannot establish that the page supports the claim.

The runner filters path-only proposals when the brand, aliases or topics and the URL name clearly different supported programming languages. A Python site can retain a Python versus Kotlin comparison. A reviewed migration exercise can also justify a cross-language example. Unclear matches remain candidates. The rules cover a small English and Korean vocabulary. Standalone sitemap analysis has no brand context.

Replay the [synthetic idea cases](../examples/idea-quality.json) offline with `python3 -B -m unittest tests.test_idea_quality`. Cases check topic fit, reusable worksheets versus template-engine tutorials, technical data versus datasets, and whether a proposal includes a usable test. The fixture also supports paired comparisons. Each prompt contains a JSON discovery example with one resource. The expected decision is `skip`, `page` or `path` with its resource type. Treat these checks as regression evidence. For a fresh live sample, verify that the proposed output solves a real task on the cited page, that its acceptance check is observable and that an existing equivalent has been considered. Record ambiguous cases separately.
