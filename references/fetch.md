# Live backlink verification

Use only reviewed public source pages. Each request reveals the caller's IP address and the requested URL to the provider. Check the site's terms and access rules first. Keep the manifest and resulting snapshots private. URLs must be free of credentials and sensitive query parameters.

Create a JSON manifest outside the repository. Use one entry per original source URL. Set prior_live only when a previous successful check found a link for that URL and the same exact target hostname.

```json
{
  "site": "studio.example",
  "brand": "Studio",
  "keywords": ["design guide"],
  "pages": [
    {"url": "https://journal.example/resources", "prior_live": true},
    {"url": "https://tools.example/reviews"}
  ]
}
```

Replace the fictional hosts. Pick a fresh output directory under an existing private parent.

```sh
python3 -B scripts/verify_links.py sources.json --live --output check-001
python3 -B scripts/audit.py check-001/001.json
```

The CLI requires `--live`. It fetches up to 100 pages sequentially. It checks public DNS addresses before each connection, pins the socket to a validated address and validates TLS for the original hostname. Only default HTTP and HTTPS ports are allowed. The client follows up to four redirects, rejects TLS downgrades and uses a ten-second socket timeout. DNS resolution and the entire batch have no hard wall-clock deadline. There are no automatic retries, cookies, proxy credentials or JavaScript execution.

The report is emitted on stdout and saved in `report.json`. Each row keeps the requested URL for historical comparisons, the final URL attempted, redirects, status, UTC check time and the name of its numbered replay manifest. A replay checks the final URL against its saved snapshot without network access.

The client saves only recognized, complete static HTML (up to 8 MiB). Inspect HTML as untrusted text. Blocked or incomplete checks, common challenge pages and empty script shells remain unknown. Detection is heuristic. Check a rendered page manually before acting on an apparent loss, especially after redirects or on JavaScript-heavy sites. Inspect the exact href when tracking a specific page. A link to another page on the same target host still counts as live.
