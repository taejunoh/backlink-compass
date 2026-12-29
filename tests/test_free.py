"""Offline checks for recovery decisions and the no-provider reporting path."""
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from scripts import audit, gsc, mentions, outreach_tracker, project, reclaim, sitemaps, weekly_report

EX = Path(__file__).resolve().parents[1] / "examples"
OLD = "https://studio.example/old-checklist"
SITE = "studio.example"


def response(status, location=None):
    conn = MagicMock()
    reply = conn.getresponse.return_value.__enter__.return_value
    reply.status = status
    reply.getheader.side_effect = {"Location": location}.get
    return conn


class RecoveryTests(unittest.TestCase):
    def test_deduplicate_fragment_and_preserve_sources(self):
        data = gsc.load(SITE, [EX / "gsc.csv"])
        data["links"].append({"source_url": "https://second.example/post", "target_url": OLD + "#toc"})
        result = reclaim.check(data, statuses=project.read(EX / "statuses.json"))
        self.assertEqual(len(result["destinations"]), 2)
        self.assertEqual(len(result["destinations"][0]["sources"]), 2)
        self.assertEqual(result["counts"]["broken"], 1)
        self.assertEqual(result["counts"]["reachable"], 1)

    def test_direct_audit_and_unknown(self):
        result = reclaim.check(audit.audit(EX / "audit.json"), statuses={})
        self.assertEqual(result["counts"]["unknown"], 2)
        self.assertEqual(result["counts"]["broken"], 0)

    @patch("scripts.reclaim.web.connection")
    def test_preflight(self, connect):
        for values in ([], [OLD, "https://evil.example/problem"], [OLD + str(i) for i in range(101)],
                       ["https://user:pw@studio.example/"]):
            with self.assertRaises(ValueError):
                reclaim.check({"site": SITE, "targets": values}, live=True)
        connect.assert_not_called()

    @patch("scripts.reclaim.web.connection")
    def test_redirects(self, connect):
        for status, expected in [(200, "redirected"), (404, "broken"), (410, "broken"),
                                 (429, "unknown"), (503, "unknown")]:
            connect.side_effect = [response(301, "/next"), response(status)]
            row = reclaim.probe(OLD, SITE)
            self.assertEqual(row["state"], expected)
            self.assertEqual(row["final_url"], "https://studio.example/next")

    @patch("scripts.reclaim.web.connection")
    def test_stop_before_downgrade_loop_or_cross_host(self, connect):
        for dest, expected in [(OLD, "unknown"), ("http://studio.example/", "unknown"),
                               ("https://outside.example/new", "external_redirect")]:
            connect.reset_mock()
            connect.return_value = response(302, dest)
            self.assertEqual(reclaim.probe(OLD, SITE)["state"], expected)
            connect.assert_called_once()

    def test_no_guessed_target(self):
        with self.assertRaises(ValueError):
            reclaim.check({"site": SITE, "sources": ["https://publisher.example/"]}, statuses={})


class FreeReportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "studio"
        self.day = date(2026, 1, 1)

    @patch("socket.getaddrinfo", side_effect=AssertionError("offline test attempted DNS"))
    def test_no_provider_flow(self, dns):
        project.init(self.root, project.read(EX / "profile.json"))
        imported = gsc.load(SITE, [EX / "gsc.csv"])
        reports = dict(gsc=imported,
                       recovery=reclaim.check(imported, statuses=project.read(EX / "statuses.json")),
                       mentions=mentions.scan(EX / "mentions.json"),
                       sitemap=sitemaps.analyze(str(EX / "sitemap-rival.xml"), str(EX / "sitemap-own.xml")))
        paths = {key: self.root / (key + ".json") for key in reports}
        for key, value in reports.items():
            project.save(paths[key], value)
        folder = weekly_report.build(self.root, self.day, **paths)
        md = (folder / "report.md").read_text()
        for value in ("Sources without a known target: 1", "1 broken", "1 unlinked", "HTTP 404",
                      "/tools/contrast", "/templates/contrast", "Resource hypothesis"):
            self.assertIn(value, md)
        run = project.read(folder / "run.json")
        self.assertFalse(run["ledger"])
        self.assertIn("journal.example", run["gsc_hosts"])
        next_run = weekly_report.build(self.root, date(2026, 1, 8), gaps=EX / "gaps.json")
        self.assertNotIn("journal.example", project.read(next_run / "run.json")["known"])
        dns.assert_not_called()

    def test_unidentified_empty_inventory_cannot_establish_a_gap(self):
        project.init(self.root, project.read(EX / "profile.json"))
        empty = self.root / "empty.xml"
        empty.write_text("<urlset/>")
        path = self.root / "comparison.json"
        project.save(path, sitemaps.analyze(EX / "sitemap-rival.xml", empty))
        folder = weekly_report.build(self.root, self.day, sitemap=path)
        report = (folder / "report.md").read_text()
        self.assertIn("Comparison unavailable", report)
        self.assertNotIn("Paths only", report)
        self.assertNotIn("Resource hypothesis", report)

    def test_site_only_and_opt_out(self):
        project.init(self.root, {"site": SITE})
        path = self.root / "brand.json"
        data = mentions.scan(EX / "mentions.json")
        url = next(r["url"] for r in data["pages"] if r["state"] == "unlinked")
        project.save(path, data)
        first = weekly_report.build(self.root, self.day, mentions=path)
        self.assertIn(url, (first / "report.md").read_text())
        outreach_tracker.record(self.root, audit.http_host(url), "opt_out", "2026-01-02")
        later = weekly_report.build(self.root, date(2026, 1, 8), mentions=path)
        self.assertNotIn(url, (later / "report.md").read_text())

    def test_site_mismatch(self):
        project.init(self.root, {"site": "another.example"})
        path = self.root / "gsc.json"
        project.save(path, gsc.load(SITE, [EX / "gsc.csv"]))
        with self.assertRaises(ValueError):
            weekly_report.build(self.root, self.day, gsc=path)
        self.assertEqual(project.history(self.root), [])
