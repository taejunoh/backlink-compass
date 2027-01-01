"""Collect public, static HTML for link checks. CLI requires explicit --live."""

import argparse
from datetime import datetime, timezone
from html.parser import HTMLParser
import http.client
import ipaddress
import json
from pathlib import Path
import re
import socket
import time
from urllib.parse import quote, urljoin, urlsplit

if __package__:
    from . import audit
else:
    import audit

REDIRECTS = {301, 302, 303, 307, 308}
MAX_REDIRECTS = 4
TIMEOUT = 10
# The passive JS detection beacon is also embedded in ordinary static articles.
# Active challenges, refresh pages and empty shells still remain unverified.
CHALLENGE = re.compile(
    r'<title[^>]*>\s*(?:just a moment|access denied|attention required|captcha|'
    r'security check|robot check|sign in\b|log in\b)|cf-chl-|/cdn-cgi/challenge-platform/(?!scripts/jsd/main[.]js\b)'
    r'|verify (?:that )?you are (?:a )?human|enable javascript and cookies to continue',
    re.I,
)


def endpoint(url):
    name = audit.http_host(url)
    parts = urlsplit(url)
    port = 443 if parts.scheme == "https" else 80
    if parts.port not in (None, port) or any(ord(c) < 32 or ord(c) == 127 for c in url):
        raise ValueError("invalid URL or nonstandard port")
    return name, port


def public_address(name, port):
    # Reject mixed answers and IPv6 transition addresses. Use only the validated
    # socket address for connect(). Keep the original hostname for SNI and Host.
    answers = socket.getaddrinfo(name + ".", port, type=socket.SOCK_STREAM)
    if not answers:
        raise ValueError("no addresses")
    for family, _, _, _, addr in answers:
        ip = ipaddress.ip_address(addr[0])
        if (family not in (socket.AF_INET, socket.AF_INET6) or not ip.is_global
                or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                or ip.is_unspecified or ip.is_private or
                (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo
                                      or ip.is_site_local or addr[3]))):
            raise ValueError("nonpublic address")
    return answers[0][0], answers[0][4]


def connection(name, port):
    family, address = public_address(name, port)

    def dial(*args, **kwargs):
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(TIMEOUT)
            sock.connect(address)
            return sock
        except BaseException:
            sock.close()
            raise

    cls = http.client.HTTPSConnection if port == 443 else http.client.HTTPConnection
    conn = cls(name, port, timeout=TIMEOUT)
    conn._create_connection = dial
    return conn


class StaticContent(HTMLParser):
    """Check for static body text or an anchor without executing page code."""

    def __init__(self):
        super().__init__()
        self.suppressed = []
        self.has_anchor = False
        self.has_text = False

    def handle_starttag(self, tag, attrs):
        if tag in {"head", "script", "style", "noscript", "template", "title"}:
            self.suppressed.append(tag)
        elif tag == "a" and not self.suppressed and dict(attrs).get("href"):
            self.has_anchor = True

    def handle_endtag(self, tag):
        if self.suppressed and self.suppressed[-1] == tag:
            self.suppressed.pop()

    def handle_data(self, data):
        if not self.suppressed and data.strip().casefold().rstrip(".…") not in {
            "", "loading", "please wait", "loading page", "loading content"
        }:
            self.has_text = True


def read_html(response):
    if response.headers.get_content_type() not in ("text/html", "application/xhtml+xml"):
        raise ValueError("non-HTML response")
    if (response.getheader("Content-Encoding", "identity").lower() != "identity"
            or response.getheader("Content-Range") is not None
            or response.getheader("cf-mitigated") == "challenge"):
        raise ValueError("encoded, partial or challenged response")
    size = response.getheader("Content-Length")
    if size is not None and (not size.isdecimal() or int(size) > audit.MAX_BYTES):
        raise ValueError("invalid or excessive length")
    deadline = time.monotonic() + TIMEOUT
    data = bytearray()
    while len(data) <= audit.MAX_BYTES:
        if time.monotonic() > deadline:
            raise TimeoutError
        chunk = response.read1(min(65536, audit.MAX_BYTES + 1 - len(data)))
        if not chunk:
            break
        data.extend(chunk)
    if len(data) > audit.MAX_BYTES or (size is not None and len(data) != int(size)):
        raise ValueError("oversized or incomplete response")
    charset = response.headers.get_content_charset("utf-8").lower()
    if charset not in {"utf-8", "utf8", "us-ascii", "iso-8859-1", "windows-1252"}:
        raise ValueError("unsupported charset")
    html = data.decode(charset)
    if (not re.search(r"</(?:body|html)\s*>", html, re.I) or CHALLENGE.search(html)
            or re.search(r'<meta\b[^>]*http-equiv\s*=\s*["\']?refresh', html, re.I)):
        raise ValueError("incomplete page, refresh or possible challenge")
    # Refuse empty JS app shells without treating inaccessible content as lost.
    probe = StaticContent()
    try:
        probe.feed(html)
        probe.close()
    except AssertionError as exc:
        raise ValueError("malformed HTML") from exc
    if not probe.has_text and not probe.has_anchor:
        raise ValueError("no static page content")
    if len(html.encode()) > audit.MAX_BYTES:
        raise ValueError("oversized UTF-8 snapshot")
    return html


def fetch(url, site, info):
    for hop in range(MAX_REDIRECTS + 1):
        info.update(final_url=url, status=None)
        name, port = endpoint(url)
        if name == site:
            raise ValueError("source resolved to the target site")
        parts = urlsplit(url)
        path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
        if parts.query:
            path += "?" + quote(parts.query, safe="?/%:@!$&'()*+,;=-._~")
        conn = connection(name, port)
        try:
            conn.request("GET", path, headers={"User-Agent": "BacklinkCompass/1.0",
                                               "Accept": "text/html, application/xhtml+xml"})
            with conn.getresponse() as response:
                info["status"] = response.status
                if response.status in REDIRECTS:
                    location = response.getheader("Location")
                    if not location or hop == MAX_REDIRECTS:
                        raise ValueError("unresolved redirect")
                    dest = urljoin(url, location)
                    if port == 443 and urlsplit(dest).scheme != "https":
                        raise ValueError("HTTPS downgrade")
                    info["redirects"].append({"url": url, "status": response.status})
                    url = dest
                    continue
                return read_html(response) if response.status == 200 else None
        finally:
            conn.close()


def save(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


def verify(manifest: Path, output: Path):
    """Perform a live batch. Ignore all prefilled snapshot paths and status codes."""
    config = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict) or not isinstance(config.get("pages"), list):
        raise ValueError("expected a pages array")
    if not 1 <= len(config["pages"]) <= 100:
        raise ValueError("expected 1 to 100 pages")
    site = audit.host(config.get("site"))
    if "brand" in config:
        audit.normalized(config["brand"])
    if not isinstance(config.get("keywords", []), list):
        raise ValueError("expected a keywords array")
    for keyword in config.get("keywords", []):
        audit.normalized(keyword)
    seen = set()
    for page in config["pages"]:
        if not isinstance(page, dict) or type(page.get("prior_live", False)) is not bool:
            raise ValueError("invalid page or prior_live flag")
        endpoint(page.get("url"))
        if page["url"] in seen:
            raise ValueError("duplicate URL")
        seen.add(page["url"])

    output.mkdir(mode=0o700)
    defaults = {k: config[k] for k in ("site", "keywords", "brand") if k in config}
    report = {"site": site, "counts": {}, "anchors": {}, "pages": []}
    for n, page in enumerate(config["pages"], 1):
        url = page["url"]
        info = dict(url=url, final_url=url, status=None, redirects=[],
                    checked_at=datetime.now(timezone.utc).isoformat())
        try:
            html = fetch(url, site, info)
        except (OSError, http.client.HTTPException, ValueError, RecursionError) as exc:
            info["reason"] = str(exc) if type(exc) is ValueError else type(exc).__name__
            html = None
        # Some publishers return nonstandard denial codes (e.g. 999). Keep the
        # observation, but never feed invalid status codes to strict offline replay.
        if info["status"] is not None and not 100 <= info["status"] <= 599:
            info.update(observed_status=info["status"], status=None,
                        reason="nonstandard HTTP status")
            html = None
        observation = dict(status=info["status"], prior_live=page.get("prior_live", False))
        try:
            endpoint(info["final_url"])
            observation["url"] = info["final_url"]
        except ValueError:
            observation["url"] = url
        if html is not None:
            observation["html"] = f"{n:03}.html"
            (output / observation["html"]).write_text(html, encoding="utf-8")
        replay = output / f"{n:03}.json"
        save(replay, {**defaults, "pages": [observation]})
        checked = audit.audit(replay)
        row = checked["pages"][0]
        if row["state"] == "unknown":
            info.setdefault("reason", "no complete static HTML")
        report["pages"].append({**row, **info, "replay": replay.name})
        for key in ("counts", "anchors"):
            for label, count in checked[key].items():
                report[key][label] = report[key].get(label, 0) + count
    save(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--live", action="store_true", required=True,
                        help="allow public HTTP(S) requests")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.manifest, args.output), indent=2, ensure_ascii=False))
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
