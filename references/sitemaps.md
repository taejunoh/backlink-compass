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
