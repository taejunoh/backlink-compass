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
        for name, fn in [("time.sleep", lambda delay: None), ("sitemaps.fetch", sitemap), ("verify_links.fetch", html),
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

    def test_rank_verified_pages_before_applying_cap(self):
        popular = "https://studio.example/zzz"
        noise = [dict(href=f"https://studio.example/a{i}") for i in range(25)]
        pages = [dict(url=f"https://journal.example/{i}", state="live",
                      links=[dict(href=popular)] + (noise * 12 if not i else [])) for i in range(10)]
        historical = "https://studio.example/yyy"
        data = research.destinations(dict(site=HOST, targets=[historical], incoming_links={historical: 600}),
                                     dict(site=HOST, pages=pages), [])
        self.assertEqual(self.reclaim.call_count, 20)
        self.assertEqual([r["url"] for r in data["destinations"][:2]], [historical, popular])
        self.assertEqual(len(data["excluded"]), 7)

    def test_competitors_overlapping_and_invalid_do_not_abort(self):
        rivals = ["rival.example", "www.rival.example", "docs.rival.example", "bad host",
                  "www.studio.example", "second.example", "third.example", "fourth.example"]
        data = research.run(HOST, dict(competitors=rivals, sources=[SOURCE]), self.root / "rivals")
        self.assertEqual(data["competitors"], ["rival.example", "second.example", "third.example"])
        self.assertEqual(data["audit"]["counts"]["live"], 1)
        self.assertEqual(len(data["sitemaps"]), 3)
        self.assertTrue(data["notes"])

    def test_sitemap_ideas_survive_search_and_reviewed_briefs(self):
        pricing = "https://rival.example/pricing"
        brief = dict(source_url=pricing, title="Cost model", input="Users", output="Price",
                     effort="Low", value="Transparent pricing", test="Check one user")
        for i, briefs in enumerate([[], [brief, brief]]):
            data = research.run(HOST, dict(competitors=["rival.example"], resources=[pricing],
                                briefs=briefs), self.root / f"merged{i}")
            self.assertEqual([r["basis"] for r in data["ideas"]], ["page"] * i + ["path"])
            self.assertEqual(data["ideas"][-1]["priority"], i+1)
            self.assertIn("contrast checker", (self.root / f"merged{i}" / "report.md").read_text())

    def test_bare_and_www_destinations_without_expanding_to_subdomains(self):
        for site, alias in [(HOST, "www." + HOST), ("www." + HOST, HOST)]:
            def page(url, target, info):
                info.update(status=200)
                return (f'<html><body>Studio Kit <a href="https://{alias}/old">Go</a>'
                        f'<a href="https://docs.{HOST}/ignore">Other</a></body></html>')
            self.verify_links.side_effect = page
            data = research.run(site, dict(brand="Studio Kit", sources=[SOURCE]), self.root / site)
            self.assertEqual(data["mentions"]["counts"]["linked"], 1)
            self.assertEqual(data["audit"]["pages"][0]["alternate_links"][0]["href"], f"https://{alias}/old")
            self.assertEqual([r["url"] for r in data["recovery"]["destinations"]], [f"https://{alias}/old"])
            self.reclaim.assert_called_with(f"https://{alias}/old", alias)
            self.assertNotIn("missing", (self.root / site / "report.md").read_text())

    def test_alternate_recovery_can_feed_weekly_report_but_unrelated_host_cannot(self):
        home = self.root / "history"
        site = "www." + HOST
        project.init(home, dict(site=site))
        data = research.run(site, dict(brand="Studio Kit", sources=[SOURCE]), self.root / "run")
        path = self.root / "recovery.json"
        project.save(path, data["recovery"])
        folder = weekly_report.build(home, date(2026, 1, 1), recovery=path)
        self.assertIn("1 reachable", (folder / "report.md").read_text())
        data["recovery"]["destinations"][0]["url"] = "https://unrelated.example/"
        bad = self.root / "bad.json"
        project.save(bad, data["recovery"])
        with self.assertRaisesRegex(ValueError, "destination host mismatch"):
            weekly_report.build(home, date(2026, 1, 2), recovery=bad)

    def test_rate_limit_stops_same_host_and_keeps_other_work(self):
        self.reclaim.side_effect = lambda url, host: dict(url=url, status=429, state="unknown")
        notes = []
        data = research.destinations(dict(site=HOST, targets=[OLD, NEW]), None, notes)
        self.assertEqual(self.reclaim.call_count, 1)
        self.assertEqual(data["counts"]["unknown"], 1)
        self.assertEqual(len(data["excluded"]), 1)
        self.assertIn("429", str(notes))

    def test_technical_data_tutorials_are_not_datasets(self):
        rows = research.ideas.suggest(["https://rival.example/tutorial/extra-data-types/",
                                       "https://rival.example/advanced/stream-data/"], [], "en")
        self.assertNotIn("research", [r["kind"] for r in rows])
