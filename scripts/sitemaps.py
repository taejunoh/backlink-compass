"""Compare sitemap URL inventories. Network access requires --live."""
import argparse
from collections import Counter, deque
import gzip
import http.client
import io
import json
from pathlib import Path
import re
import time
from urllib.parse import quote, urljoin, urlsplit
import xml.etree.ElementTree as ET
import zlib

if __package__:
    from . import ideas, verify_links as web
else:
    import ideas
    import verify_links as web

MAX_BYTES = 4 * 1024 * 1024
NAMESPACE = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
ERRORS = (ValueError, OSError, EOFError, http.client.HTTPException, ET.ParseError, zlib.error)


def fetch(url, host):
    for hop in range(web.MAX_REDIRECTS + 1):
        name, port = web.endpoint(url)
        if name != host:
            raise ValueError("off-host sitemap request")
        parts = urlsplit(url)
        path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
        if parts.query:
            path += "?" + quote(parts.query, safe="?/%:@!$&'()*+,;=-._~")
        conn = web.connection(name, port)
        try:
            conn.request("GET", path, headers={"User-Agent": "BacklinkCompass/1.0",
                                               "Accept-Encoding": "identity"})
            with conn.getresponse() as response:
                if response.status in web.REDIRECTS:
                    location = response.getheader("Location")
                    if not location or hop == web.MAX_REDIRECTS:
                        raise ValueError("redirect limit or missing destination")
                    url = urljoin(url, location)
                    if port == 443 and urlsplit(url).scheme != "https":
                        raise ValueError("HTTPS downgrade")
                    continue
                if response.status != 200 or response.getheader("Content-Range"):
                    raise ValueError(f"unusable sitemap response (HTTP {response.status})")
                length = response.getheader("Content-Length")
                if length is not None and (not length.isdecimal() or int(length) > MAX_BYTES):
                    raise ValueError("invalid or oversized sitemap length")
                deadline = time.monotonic() + web.TIMEOUT
                buf = bytearray()
                while len(buf) <= MAX_BYTES:
                    if time.monotonic() > deadline:
                        raise TimeoutError
                    data = response.read1(min(65536, MAX_BYTES + 1 - len(buf)))
                    if not data:
                        break
                    buf.extend(data)
                if length is not None and len(buf) != int(length):
                    raise ValueError("incomplete sitemap")
                return bytes(buf)
        finally:
            conn.close()


def parse(data):
    if len(data) > MAX_BYTES:
        raise ValueError("oversized sitemap")
    if data.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or b"\x00" in data or re.search(br"<!\s*(?:DOCTYPE|ENTITY)", data, re.I):
        raise ValueError("oversized or unsafe XML")
    doc = io.StringIO(data.decode("utf-8-sig"))
    depth = nodes = 0
    entries = []
    for event, node in ET.iterparse(doc, events=("start", "end")):
        if event == "start":
            depth += 1
            nodes += 1
            if depth > 32 or nodes > 200000:
                raise ValueError("excessive XML complexity")
            if depth == 1:
                ns = NAMESPACE if node.tag.startswith(NAMESPACE) else ""
                if node.tag not in (ns + "urlset", ns + "sitemapindex"):
                    raise ValueError("expected sitemapindex or urlset")
                index = node.tag == ns + "sitemapindex"
            continue
        if depth == 2:
            if node.tag == ns + ("sitemap" if index else "url"):
                entries.append((node.findtext(ns + "loc") or "").strip())
            node.clear()
        depth -= 1
    return index, entries


def local_child(root, loc):
    name = Path(urlsplit(loc).path).name
    if not re.fullmatch(r"[\w.-]+\.xml(?:\.gz)?", name, re.ASCII):
        raise ValueError("expected sibling .xml or .xml.gz")
    path = root / name
    if path.is_symlink() or not path.is_file():
        raise ValueError("missing or unsafe local child")
    return path


def inventory(source, *, live=False, max_files=5, max_urls=5000):
    if not (1 <= max_files <= 20 and 1 <= max_urls <= 50000):
        raise ValueError("use 1–20 files and 1–50000 URLs")
    source = str(source)
    remote = "://" in source
    if remote and not live:
        raise ValueError("remote sitemap requires --live")
    host = web.endpoint(source)[0] if remote else None
    root = None if remote else Path(source).resolve().parent
    queue = deque([source if remote else Path(source).resolve()])
    visited, urls, files, skipped = set(), set(), [], Counter()
    while queue and len(visited) < max_files:
        item = queue.popleft()
        if item in visited:
            continue
        visited.add(item)
        try:
            if remote:
                data = fetch(item, host)
            else:
                with item.open("rb") as stream:
                    data = stream.read(MAX_BYTES + 1)
            index, entries = parse(data)
        except ERRORS as error:
            if len(visited) == 1:
                raise
            skipped["child_" + type(error).__name__] += 1
            continue
        files.append({"source": item if remote else item.name, "index": index,
                      "entries": len(entries)})
        if not entries:
            skipped["empty_sitemap"] += 1
        for loc in entries:
            try:
                if len(loc) > 2048 or "#" in loc:
                    raise ValueError("invalid loc")
                name, port = web.endpoint(loc)
                if host is None:
                    host = name
                if name != host:
                    skipped["off_host"] += 1
                    continue
                if index:
                    if remote and urlsplit(item).scheme == "https" and port != 443:
                        raise ValueError("HTTPS downgrade")
                    child = loc if remote else local_child(root, loc)
                    if child in visited or child in queue:
                        skipped["duplicate_child"] += 1
                    elif len(visited) + len(queue) >= max_files:
                        skipped["file_limit"] += 1
                    else:
                        queue.append(child)
                elif len(urls) < max_urls:
                    urls.add(loc)
                elif loc not in urls:
                    skipped["url_limit"] += 1
            except (ValueError, OSError):
                skipped["invalid_or_unavailable_loc"] += 1
        if len(urls) >= max_urls and queue:
            skipped["url_limit"] += len(queue)
            break
    paths = {urlsplit(url).path or "/" for url in urls}
    sections = Counter(path.strip("/").split("/")[0] or "/" for path in paths)
    return dict(host=host, files=files, urls=sorted(urls), url_count=len(urls),
                sections=dict(sorted(sections.items())), skipped=dict(skipped), partial=bool(skipped))


def compare(rival, own=None, language="en"):
    result = dict(competitor=rival, own=own, comparison="inventory_only",
                  competitor_only_sections=[], competitor_only_paths=[], ideas=[])
    if own is None:
        return result
    if not rival["urls"] or not own["urls"]:
        result["comparison"] = "unavailable"
        return result

    def paths(report):
        return {urlsplit(u).path or "/" for u in report["urls"]}

    exclusive = paths(rival) - paths(own)
    candidates = [u for u in rival["urls"] if (urlsplit(u).path or "/") in exclusive]
    result.update(comparison="partial" if rival["partial"] or own["partial"] else "sample",
                  competitor_only_sections=sorted(rival["sections"].keys() - own["sections"].keys()),
                  competitor_only_paths=sorted(exclusive),
                  ideas=ideas.suggest(candidates, own["urls"], language))
    return result


def analyze(competitor, own=None, *, language="en", **opts):
    rival = inventory(competitor, **opts)
    baseline = inventory(own, **opts) if own else None
    return compare(rival, baseline, language)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("competitor")
    cli.add_argument("--own")
    cli.add_argument("--language", choices=("en", "ko"), default="en")
    cli.add_argument("--live", action="store_true")
    cli.add_argument("--max-files", type=int, default=5)
    cli.add_argument("--max-urls", type=int, default=5000)
    try:
        print(json.dumps(analyze(**vars(cli.parse_args())), indent=2, ensure_ascii=False))
    except ERRORS as exc:
        cli.error(str(exc))
