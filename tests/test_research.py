"""Exercise the complete domain workflow with deterministic public web doubles."""
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import project, research, weekly_report

HOST = "studio.example"
SOURCE = "https://journal.example/post"
OLD = "https://studio.example/old"
NEW = "https://studio.example/new"


def html(url, site, info):
    info.update(status=200)
    link = f'<a href="{NEW}">Kit</a>' if url == SOURCE else ""
    return f"<html><body>Studio-Kit's features. 스튜디오 키트를 소개합니다. {link}</body></html>"


def sitemap(url, host):
    if url.endswith("robots.txt"):
        return f"Sitemap: https://elsewhere.example/map.xml\nSitemap: https://{host}/map.xml".encode()
    if url != f"https://{host}/map.xml":
        raise AssertionError(url)
    path = "/tools/contrast" if host != HOST else "/about"
    return f"<urlset><url><loc>https://{host}{path}</loc></url></urlset>".encode()


def probe(url, site):
    return dict(url=url, state="broken" if url == OLD else "reachable", status=404 if url == OLD else 200)


class ResearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name, fn in [("sitemaps.fetch", sitemap), ("verify_links.fetch", html),
                         ("reclaim.probe", probe)]:
            obj = patch("scripts.research." + name, side_effect=fn)
            setattr(self, name.split(".")[0], obj.start())
            self.addCleanup(obj.stop)

    def test_all_stages_bilingual(self):
        for lang, brand, header in [("ko", "스튜디오 키트", "링크 페이지,대상 페이지"),
                                    ("en", "Studio Kit", "Linking page,Target page")]:
            path = self.root / (lang + ".csv")
            path.write_text(f"{header}\n{SOURCE},{OLD}\n", encoding="utf-8")
            output = self.root / lang
            data = research.run(HOST, dict(brand=brand, competitors=["rival.example"],
                                sources=[SOURCE, "https://second.example/review"]),
                                output, [path], lang)
            self.assertEqual(data["audit"]["counts"]["live"], 1)
            self.assertEqual(data["opportunities"], ["https://second.example/review"])
            self.assertEqual(data["recovery"]["pair_checks"][0]["state"], "changed")
            self.assertEqual(data["recovery"]["counts"]["broken"], 1)
            self.assertEqual(data["sitemaps"][0]["comparison"], "sample")
            self.assertEqual(data["ideas"][0]["kind"], "tool")
            self.assertEqual(project.read(output / "research.json"), data)
            report = (output / "report.md").read_text(encoding="utf-8")
            self.assertIn("도착지 복구" if lang == "ko" else "Destination recovery", report)
            self.assertIn("HTTP 404", report)
        self.assertEqual(self.verify_links.call_count, 4)

    def test_missing_inputs_and_failed_inventory(self):
        self.sitemaps.side_effect = OSError
        data = research.run(HOST, {}, self.root / "empty", [self.root / "missing.csv"])
        self.assertIsNone(data["audit"])
        self.assertIsNone(data["recovery"])
        self.assertFalse(data["ideas"])
        self.assertTrue(data["notes"])
        self.verify_links.assert_not_called()

    def test_known_history_and_lost_link(self):
        home = self.root / "private"
        project.init(home, dict(site=HOST))
        checks = self.root / "baseline.json"
        project.save(checks, dict(site=HOST, counts={"live": 1}, anchors={}, pages=[
            dict(url=SOURCE, status=200, state="live", links=[dict(href=OLD, anchor="Kit", rel=[])])]))
        weekly_report.build(home, date(2026, 1, 1), audit=checks)
        data = research.run(HOST, {}, self.root / "repeat", history=home)
        self.assertEqual(data["changes"]["lost"][0]["href"], OLD)
        self.assertEqual(len(project.history(home)), 1)

    def test_bounded_automatic_checks(self):
        urls = [SOURCE + str(i) for i in range(24)]
        denied = [SOURCE + "?key=1", "https://studio.example/", SOURCE + "/%6cogout",
                  "https://user@third.example/", SOURCE + "/unsubscribe"]
        data = research.run(HOST, dict(sources=denied + urls), self.root / "max")
        self.assertEqual([r["url"] for r in data["audit"]["pages"]], urls[:20])
        self.assertEqual(self.verify_links.call_count, 20)
        self.assertTrue(data["notes"])

    def test_news_and_unrelated_locales(self):
        rows = research.ideas.suggest(["https://example.org/de/news/report-security-issues",
                                       "https://example.org/fr/docs/exemple",
                                       "https://example.org/en/advanced/templates/",
                                       "https://example.org/ko/tools/contrast"], [], "ko")
        self.assertEqual(len(rows), 1)

    def test_prioritize_reviewed_resources_and_drop_unrelated_slugs(self):
        page = "https://example.org/python-programming"
        reports = [{"competitor": {"urls": ["https://example.org/tools/kotlin"]}}]
        brief = dict(source_url=page, title="Python runner", input="Expression", output="Answer",
                     effort="Medium", value="Reproducible lesson", test="2 + 2 yields 4")
        ranked = research.opportunities({"briefs": [brief]}, [page], reports, None, "en")
        self.assertEqual(ranked, [dict(brief, basis="page", priority=1)])
        self.assertEqual(research.opportunities({"briefs": [brief]}, [page + "/other"],
                                                reports, None, "en"), [])

    def test_deduplicate_empty_root_path(self):
        base = "https://" + HOST
        imported = dict(site=HOST, targets=[base, base + "/", base + "/#top", NEW, NEW + "/"])
        data = research.destinations(imported, None, [])
        self.assertEqual({r["url"] for r in data["destinations"]}, {base + "/", NEW, NEW + "/"})
        self.assertEqual(self.reclaim.call_count, 3)
