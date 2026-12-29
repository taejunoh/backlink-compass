import gzip
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import sitemaps as sm

EX = Path(__file__).resolve().parents[1] / "examples"
URL = "https://rival.example/sitemap.xml"


def index(*names):
    return ("<sitemapindex>" + "".join(f"<sitemap><loc>{name}</loc></sitemap>"
                                      for name in names) + "</sitemapindex>").encode()


class Sitemaps(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "index.xml"

    def test_demo(self):
        report = sm.analyze(EX / "sitemap-rival.xml", EX / "sitemap-own.xml")
        self.assertEqual(report["competitor_only_sections"], ["templates", "tools"])
        self.assertEqual(report["competitor_only_paths"], ["/templates/contrast", "/tools/contrast"])
        self.assertFalse(report["competitor"]["partial"])

    def test_local_index_and_gzip(self):
        child = "https://alpha.example/path/child.xml.gz"
        self.file.write_bytes(index(child, child, "https://other.example/foreign.xml"))
        (self.root / "child.xml.gz").write_bytes(gzip.compress((EX / "sitemap-rival.xml").read_bytes()))
        with patch.object(sm, "fetch") as request:
            data = sm.inventory(self.file, live=True)
            request.assert_not_called()
        self.assertEqual(data["url_count"], 4)
        self.assertEqual(data["skipped"], {"duplicate_child": 1, "off_host": 1})

    def test_no_symlink(self):
        self.file.write_bytes(index("https://alpha.example/child.xml"))
        (self.root / "child.xml").symlink_to(EX / "sitemap-rival.xml")
        self.assertEqual(sm.inventory(self.file)["url_count"], 0)
        self.assertTrue(sm.inventory(self.file)["partial"])

    def test_limit_and_nonstandard_urls(self):
        locs = ["https://alpha.example/a", "https://alpha.example/a", "https://alpha.example/b",
                "https://other.example/a", "file:///private", "https://u@alpha.example/a"]
        self.file.write_text("<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in locs)
                             + "</urlset>")
        data = sm.inventory(self.file, max_urls=1)
        self.assertEqual(data["urls"], locs[:1])
        self.assertEqual(data["skipped"], {"url_limit": 1, "off_host": 1,
                                            "invalid_or_unavailable_loc": 2})
        with self.assertRaises(ValueError):
            sm.inventory(self.file, max_files=0)

    def test_reject_unsafe_inputs(self):
        for data in [b'<!DOCTYPE urlset><urlset/>', b'<html/>', b'<urlset>\x00</urlset>',
                     b'<urlset>' + b'<a>'*40, gzip.compress(b' '*(sm.MAX_BYTES+1))]:
            with self.assertRaises(ValueError):
                sm.parse(data)

    def test_live_opt_in_and_capped_index(self):
        with patch.object(sm, "fetch", return_value=index(URL, URL + "?x", URL + "?y")) as request:
            with self.assertRaises(ValueError):
                sm.inventory(URL)
            request.assert_not_called()
            result = sm.inventory(URL, live=True, max_files=2)
            self.assertEqual(request.call_count, 2)
            self.assertTrue(result["partial"])
            self.assertGreater(result["skipped"]["file_limit"], 0)

    def test_block_redirect_cross_host_or_downgrade(self):
        for destination in ["https://different.example/a.xml", "http://rival.example/b.xml"]:
            with patch.object(sm.web, "connection") as connection:
                response = connection.return_value.getresponse.return_value.__enter__.return_value
                response.status = 302
                response.getheader.return_value = destination
                with self.assertRaises(ValueError):
                    sm.inventory(URL, live=True)
                connection.assert_called_once_with("rival.example", 443)

    def test_empty_and_incomplete_inventories(self):
        self.file.write_text("<urlset/>")
        for rival, own in [(EX / "sitemap-rival.xml", self.file), (self.file, EX / "sitemap-own.xml")]:
            result = sm.analyze(rival, own)
            self.assertEqual(result["comparison"], "unavailable")
            for key in ("competitor_only_paths", "competitor_only_sections", "ideas"):
                self.assertEqual(result[key], [])
        result = sm.analyze(EX / "sitemap-rival.xml", EX / "sitemap-own.xml", max_urls=3)
        self.assertEqual(result["comparison"], "partial")
        self.assertEqual(result["competitor_only_paths"], ["/templates/contrast"])
        self.assertEqual(sm.analyze(EX / "sitemap-rival.xml")["comparison"], "inventory_only")

    def test_localized_ideas_and_equivalent_paths(self):
        from urllib.parse import quote
        paths = ["도구/색상-대비", "ko/도구/색상_대비/", "디자인-템플릿",
                 "가이드/색상", "연구/접근성", "요금비교", "로그인", "숫자계산기"]
        self.file.write_text("<urlset>" + "".join(
            f"<url><loc>https://alpha.example/{quote(p)}</loc></url>" for p in paths) + "</urlset>")
        own = self.root / "own.xml"
        own.write_text("<urlset><url><loc>https://studio.example/templates/디자인</loc></url></urlset>")
        rows = sm.analyze(self.file, own, language="ko")["ideas"]
        self.assertEqual([r["kind"] for r in rows], ["tool", "tool", "research", "comparison", "guide"])
        self.assertEqual([r["priority"] for r in rows], list(range(1, 6)))
        self.assertIn("무료", rows[0]["title"])
        for row in rows:
            self.assertTrue(row["source_url"].startswith("https://alpha.example/"))
            for key in ("input", "output", "effort", "value", "test"):
                self.assertTrue(row[key])

    def test_english_idea_filter_and_cap(self):
        urls = ["https://alpha.example/" + p for p in (
            "free-tools/image-compressor", "en/tools/image_compressor/", "templates/Invoice",
            "blog/pricing", "how-to-compare-plans", "1234", "tools/", "guides/2025")]
        rows = sm.ideas.suggest(urls, ["https://studio.example/invoice-template/"], "en")
        self.assertEqual([r["kind"] for r in rows], ["tool", "comparison", "guide"])
        self.assertEqual(rows[0]["topic"], "image compressor")
        self.assertEqual(sm.ideas.suggest(urls[::-1], ["https://studio.example/invoice-template/"], "en"), rows)
        nested = sm.ideas.suggest(["https://alpha.example/tools/mortgage-calc/annual"], [], "ko")
        self.assertEqual(nested[0]["topic"], "mortgage calc annual")
        self.assertIn("계산식", nested[0]["input"])
        many = ["https://alpha.example/tools/check" + str(i) for i in range(20)]
        self.assertEqual(len(sm.ideas.suggest(many, [], "en")), 10)
