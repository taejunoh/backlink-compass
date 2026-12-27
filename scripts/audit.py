#!/usr/bin/env python3
"""Audit saved, complete HTML snapshots. No network access or JavaScript execution."""

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

MAX_BYTES = 8 * 1024 * 1024


def host(name):
    """Canonical DNS host for exact comparison. Deliberately keep www."""
    if not isinstance(name, str):
        raise ValueError("expected a hostname")
    name = name.removesuffix(".").encode("idna").decode("ascii").lower()
    if (len(name) > 253 or "." not in name or
            any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                for part in name.split("."))):
        raise ValueError("expected a DNS hostname such as example.com")
    return name


def http_host(url):
    if not isinstance(url, str) or any(c.isspace() or c == "\\" for c in url):
        raise ValueError("invalid URL")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.username is not None:
        raise ValueError("expected HTTP(S) URL without credentials")
    _ = parts.port  # Validate the port even though it does not affect hostname matching.
    return host(parts.hostname)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.base = None
        self.skip = []
        self.current = None
        self.found = []

    def handle_starttag(self, tag, attrs):
        if tag in ("template", "script", "style", "noscript", "textarea", "title"):
            self.skip.append(tag)
        if self.skip:
            return
        attrs = dict(reversed(attrs))
        if tag == "base" and self.base is None and "href" in attrs:
            self.base = attrs["href"] or ""
        if tag == "a":
            self.current = None
            if attrs.get("href"):
                self.current = (attrs["href"], attrs.get("rel") or "", [])
                self.found.append(self.current)
        if tag == "img" and self.current is not None:
            self.current[2].append(attrs.get("alt") or "")

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip[-1] == tag:
                self.skip.pop()
        elif tag == "a":
            self.current = None

    def handle_data(self, data):
        if self.current is not None and not self.skip:
            self.current[2].append(data)


def normalized(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("brand and keywords must be nonempty strings")
    return " ".join(value.split()).casefold()


def category(anchor, site, brand, keywords):
    text = anchor.casefold()
    if text == brand:
        return "BRAND"
    try:
        if http_host(text if "://" in text else "https://" + text) == site:
            return "URL"
    except ValueError:
        pass
    return "EXACT" if text in keywords else "OTHER"


def extract(html, url, site, brand, keywords):
    parser = Links()
    parser.feed(html)
    parser.close()
    base = urljoin(url, (parser.base or "").strip())
    for href, rel, chunks in parser.found:
        try:
            absolute = urljoin(base, href.strip())
            if http_host(absolute) != site:
                continue
        except ValueError:
            continue
        anchor = " ".join("".join(chunks).split())
        yield {"href": absolute, "anchor": anchor, "rel": sorted(set(rel.lower().split())),
               "category": category(anchor, site, brand, keywords)}


def snapshot(root, path):
    if not isinstance(path, str) or Path(path).is_absolute() or ".." in Path(path).parts:
        raise ValueError("html must be a relative snapshot path")
    file = (root / path).resolve()
    if not file.is_relative_to(root) or file.suffix.lower() != ".html" or not file.is_file():
        raise ValueError("expected a local .html file inside the manifest directory")
    with file.open("rb") as source:
        data = source.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or not data.strip():
        raise ValueError("snapshot must be nonempty and at most 8 MiB")
    return data.decode("utf-8-sig")


def audit(manifest):
    root = manifest.resolve().parent
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("pages"), list) or not data["pages"]:
        raise ValueError("expected an object with a nonempty pages array")
    site = host(data.get("site"))
    brand = normalized(data["brand"]) if "brand" in data else None
    if not isinstance(data.get("keywords", []), list):
        raise ValueError("keywords must be an array")
    keywords = {normalized(word) for word in data.get("keywords", [])}
    counts = dict.fromkeys(("live", "lost", "missing", "gone", "unknown"), 0)
    anchors = dict.fromkeys(("BRAND", "URL", "EXACT", "OTHER"), 0)
    results = []
    seen = set()
    for page in data["pages"]:
        if not isinstance(page, dict):
            raise ValueError("expected a page object")
        url = page.get("url")
        http_host(url)
        if url in seen:
            raise ValueError("duplicate page URL")
        seen.add(url)
        status = page.get("status")
        prior = page.get("prior_live", False)
        if status is not None and (type(status) is not int or not 100 <= status <= 599):
            raise ValueError("invalid HTTP status")
        if type(prior) is not bool:
            raise ValueError("prior_live must be a boolean")
        links = []
        state = "gone" if status in (404, 410) else "unknown"
        if status == 200 and page.get("html") is not None:
            html = snapshot(root, page["html"])
            links = list(extract(html, url, site, brand, keywords))
            state = "live" if links else ("lost" if prior else "missing")
        for link in links:
            anchors[link["category"]] += 1
        counts[state] += 1
        results.append({"url": url, "status": status, "state": state, "links": links})
    return {"site": site, "counts": counts, "anchors": anchors, "pages": results}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path, help="audit JSON with page URLs and local HTML paths")
    args = cli.parse_args()
    try:
        result = audit(args.manifest)
    except (ValueError, OSError, RecursionError, RuntimeError) as error:
        cli.error(str(error))
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
