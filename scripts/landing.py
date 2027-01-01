"""Assess a response already fetched by the guarded destination probe."""
import http.client
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urldefrag, urlsplit
from urllib.robotparser import RobotFileParser

if __package__:
    from . import verify_links
else:
    import verify_links


class Head(HTMLParser):
    def __init__(self):
        super().__init__()
        self.directives = []
        self.canonicals = []
        self.body = False
        self.visible = False
        self.skip = 0
        self.base = None

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if tag == "body":
            self.body = True
        if tag in ("template", "noscript", "script", "style"):
            self.skip += 1
        if self.skip or self.body:
            return
        if tag == "base" and self.base is None:
            self.base = props.get("href")
        if tag == "link" and "canonical" in (props.get("rel") or "").lower().split():
            self.canonicals.append(props.get("href") or "")
        if tag == "meta" and (props.get("name") or "").lower() in {"robots", "googlebot"}:
            self.directives.append(props.get("content") or "")

    def handle_endtag(self, tag):
        if tag in ("template", "noscript", "script", "style"):
            self.skip = max(0, self.skip-1)

    def handle_data(self, data):
        if self.body and not self.skip and data.strip():
            self.visible = True


def address(url):
    """Normalize host case, default port and empty path only."""
    host, port = verify_links.endpoint(url)
    parts = urlsplit(url)
    return parts.scheme, host, port, parts.path or "/", parts.query


def inspect(response, url):
    headers = response.headers.get_all("X-Robots-Tag", [])
    directives = [v for v in headers if not re.match(r"(?i)^(?!googlebot\s*:)[\w-]+\s*:", v.strip())]
    parser = Head()
    data = dict(html="unknown", canonical="unknown", noindex=None)
    try:
        parser.feed(verify_links.read_html(response))
        parser.close()
        directives.extend(parser.directives)
        data["html"] = "text" if parser.visible else "thin"
        data["noindex"] = False
        refs = parser.canonicals
        data["canonical"] = "missing" if not refs else "invalid"
        if len(refs) == 1 and refs[0].strip():
            target = urldefrag(urljoin(urljoin(url, parser.base or ""), refs[0].strip())).url
            data["canonical"] = "self" if address(target) == address(url) else "other"
    except (OSError, ValueError, AssertionError, http.client.HTTPException):
        pass
    if any(re.search(r"(?:^|[\s,:])(noindex|none)(?:$|[\s,])", v, re.I) for v in directives):
        data["noindex"] = True
    return data


def assess(rows, robots):
    report = []
    for row in rows:
        final = row.get("final_url", row["url"])
        data = dict(url=row["url"], final_url=final, status=row.get("status"),
                    robots="unknown", **row.get("initial", {}))
        parts = urlsplit(final)
        rules = robots.get(parts.netloc) if parts.scheme == "https" else None
        if rules is not None:
            policy = RobotFileParser()
            policy.parse(rules.splitlines())
            data["robots"] = "allow" if policy.can_fetch("Googlebot", final) else "disallow"
        report.append(data)
    return report


def render(rows, language):
    if __package__:
        from . import free_report
    else:
        import free_report
    ko = language == "ko"
    labels = {"text": "본문 있음", "thin": "본문 미확인", "self": "자기 참조", "other": "다른 주소",
              "allow": "허용", "disallow": "차단", "unknown": "미확인", "missing": "없음",
              "invalid": "잘못되거나 중복", "yes": "있음", "no": "없음"}
    def word(value):
        return labels[value] if ko else value
    lines = ["## 도착 페이지 초기 HTML" if ko else "## Landing pages before JavaScript",
             "robots.txt는 Python 기본 파서로 추정하며 실제 색인 상태는 별도 확인이 필요합니다." if ko else
             "robots.txt is an estimate using Python’s standard parser. Actual indexing is unverified."]
    for row in rows:
        noindex = {None:"unknown", True:"yes", False:"no"}[row.get("noindex")]
        lines.append(f"- {free_report.text(row['url'])} · HTTP {row['status'] or '?'} · "
                     f"HTML {word(row.get('html','unknown'))} · canonical {word(row.get('canonical','unknown'))} · "
                     f"noindex {word(noindex)} · robots.txt {word(row['robots'])}")
    return lines
