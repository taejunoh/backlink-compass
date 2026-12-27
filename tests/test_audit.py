import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.audit import audit, extract

ROOT = Path(__file__).resolve().parents[1]


class AuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "manifest.json"

    def run_page(self, **fields):
        page = {"url": "https://post.example/", "status": 200, **fields}
        self.path.write_text(json.dumps({"site": "atlas.example", "pages": [page]}))
        return audit(self.path)["pages"][0]

    def links(self, text):
        return list(extract(text, "https://post.example/story", "atlas.example",
                            "atlas", {"trail planner"}))

    def test_demo(self):
        proc = subprocess.run([sys.executable, "-B", ROOT / "scripts/audit.py",
                               ROOT / "examples/audit.json"], check=True,
                              capture_output=True, text=True, cwd=self.root)
        data = json.loads(proc.stdout)
        self.assertEqual(data["counts"], {"live": 1, "missing": 1, "lost": 1,
                                         "gone": 1, "unknown": 1})
        self.assertEqual(data["anchors"], {"BRAND": 1, "URL": 0, "OTHER": 0, "EXACT": 1})

    def test_exact_hostname_and_scheme(self):
        bad = ["https://atlas.example.evil.test", "https://atlas.example@evil.test",
               "https://evil.test/?u=atlas.example", "https://www.atlas.example/",
               "javascript:evil()", "ftp://atlas.example", "http://[bad", "/relative"]
        html = "".join(f'<a href="{url}">Ignore</a>' for url in bad)
        self.assertEqual(self.links(html), [])
        link, = self.links('<a href="//ATLAS.example.:443/about">See <em>more</em></a>')
        self.assertEqual(link["anchor"], "See more")
        self.assertEqual(link["category"], "OTHER")
        self.assertEqual(link["rel"], [])

    def test_base_and_attributes(self):
        links = self.links('''<base href="https://atlas.example/a/">
            <a href="../b" rel="UGC nofollow ugc"><img alt="Atlas"></a>
            <a href="/c">atlas.example/trails</a><a href="d">Trail&nbsp;planner</a>''')
        self.assertEqual(links[0]["href"], "https://atlas.example/b")
        self.assertEqual(links[0]["rel"], ["nofollow", "ugc"])
        self.assertEqual([x["category"] for x in links], ["BRAND", "URL", "EXACT"])

    def test_ignored_content(self):
        for tag in ("script", "template", "style", "textarea", "noscript"):
            with self.subTest(tag=tag):
                self.assertFalse(self.links(f'<{tag}><a href="//atlas.example">X</a></{tag}>'))

    def test_no_loss_from_missing_data(self):
        for code in (None, 200, 206, 301, 403, 429, 503):
            self.assertEqual(self.run_page(status=code, prior_live=True)["state"], "unknown")
        for code in (404, 410):
            self.assertEqual(self.run_page(status=code, prior_live=True)["state"], "gone")

    def test_unsafe_files(self):
        sub = self.root / "sub"
        sub.mkdir()
        external = self.root / "external.html"
        external.write_text("html")
        (sub / "link.html").symlink_to(external)
        self.path = sub / "manifest.json"
        for name in (str(external), "../external.html", "link.html", "manifest.json", "none.html"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.run_page(html=name)

    def test_bad_input(self):
        for fields in ({"url": "file:///tmp/data"}, {"status": "200"},
                       {"prior_live": "false"}, {"status": True}, {"html": {"a": 1}}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.run_page(**fields)
        (self.root / "empty.html").write_text("")
        with self.assertRaises(ValueError):
            self.run_page(html="empty.html", prior_live=True)


if __name__ == "__main__":
    unittest.main()
