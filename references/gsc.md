# Import Google Search Console external links

Use the [Search Console Links report](https://support.google.com/webmasters/answer/9049606?hl=en) for a property you manage. Export external links as CSV. For Google Sheets, download the relevant tab as CSV. If an export is a ZIP, extract just the table first. No API key, account access from the script, or third-party service is needed.

## Offline example

Run from the repository root. The [fictional drill-down](../examples/gsc.csv) contains three linking pages. Two show an alternate destination. Without the filter context the third destination is unknown.

```sh
python3 -B scripts/gsc.py --site studio.example examples/gsc.csv
```

When the selected target page is known from the report, use it with one filtered linking-page table. Here the blank row inherits the selected page. The two explicit alternate destinations still take precedence.

```sh
python3 -B scripts/gsc.py --site studio.example \
  --target https://studio.example/accessibility examples/gsc.csv
```

Never apply a guessed target to a general Latest links or More sample links export. Separate source and target lists do not establish which URL links where.

## Supported tables

The importer accepts UTF-8, including a BOM, with comma, semicolon or tab separators. Keep the first header row. Common English and Korean labels are recognized. Rename unrecognized columns to the examples below. Split target URLs by exact hostname, including www, before import.

| Input | Header examples | Usable evidence |
| --- | --- | --- |
| External source page list | Linking page, Links, 링크를 포함한 페이지 | Source URLs to recheck and publishers to exclude |
| Top linked pages | Target page, 대상 페이지 | Target URLs to check for possible recovery |
| Top linking sites | Site, Linking site, 사이트 | Known domains for suppression, without page URLs |
| Filtered linking pages | Linking page and Target URL (if different), 대상 URL(다른 경우) | Observed source and destination when known |

A generic URL column is interpreted as an owned target if the exact hostname matches the site, otherwise as an external source. Use explicit columns for ambiguous tables. Numeric summary counts are never treated as page URLs. This importer rejects source pages inside the supplied site's scope. It does not process internal link reports.

## Private workflow

Set PROJECT to a private workspace outside the checkout. Use fresh filenames and review the source URLs before any public requests.

```sh
python3 -B scripts/gsc.py --site studio.example latest.csv targets.csv sites.csv \
  --manifest "$PROJECT/sources.json" > "$PROJECT/import.json"
```

- `sources`, `targets` and `links` contain distinct page URLs and known pairs. Row counts in `coverage` are before deduplication. Unpaired counts refer to unique URLs without any known pair.
- Merge `existing` into the project profile's existing domain list to avoid pitching known publishers. Keep previous entries. Site-level exports may be broader than current, live links.
- `manifest` is shaped for [source verification](fetch.md). The optional --manifest file must be new and contain 1–100 sources. For larger exports, omit the flag and split the returned pages into batches of at most 100. Do not visit a domain-only entry as a substitute for the missing source page.
- Search Console samples links, groups by canonical URL and may retain old entries. A report entry cannot establish a live link, a lost link, or the current HTTP status of a destination.

## Prioritize target-page exports

For top linked pages, retain **Incoming links** (수신 링크, 유입 링크) as a historical count per destination. Use nonnegative integers, quoting comma-grouped values in comma-separated CSVs. When exports overlap, the highest observed count wins. Counts never create synthetic source URLs. Compare these pairs with a current audit using [destination recovery](recovery.md).

## Check a private export and create a regression fixture

Keep the original download outside the checkout. For one **unmodified** supported external-link CSV, run the offline checker with the exact site host and a new private output path. It makes no account or network requests. The example uses a fictional site.

```sh
python3 -B scripts/gsc_fixture.py --site studio.example "$PROJECT/links.csv" \
  --output "$PROJECT/synthetic-links.csv"
python3 -B scripts/gsc.py --site site.example "$PROJECT/synthetic-links.csv"
```

The checker imports the original with gsc.py and reimports a temporary synthetic copy before creating the requested file. It verifies row coverage, distinct source pages, destinations, publisher identities, observed pairs and the relative ordering of incoming counts. A mismatch, empty export, invalid input or existing output fails the command. Standard output contains a summary only. It cannot authenticate a file as a Google download.

The fixture preserves the delimiter, UTF-8 BOM when present, supported column roles, repetitions and missing destinations. It replaces URLs and publishers with reserved .example addresses, incoming counts with synthetic ranks and ignored headings with fixed labels. Ignored values are blank. It does not guess a selected drill-down target. Separate conversions use independent labels and must not be merged.

Keep both files private until reviewed. Row counts and linking patterns may still identify an organization. For a shareable test, reduce the synthetic file to the smallest reproducer, inspect every field and assert the expected import locally. Never publish a raw export or pass the generated URLs to live verification. Synthetic examples alone leave native-export validation untested.
