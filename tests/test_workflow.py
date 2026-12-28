"""Offline end-to-end scenarios. All domains, response bodies and receipt IDs are fictional."""
from datetime import date
from pathlib import Path
import tempfile
import unittest

from scripts import audit, outreach_tracker, plan, project, treg_import, weekly_report

EX = Path(__file__).resolve().parents[1] / "examples"
DAY = date(2026, 1, 7)
NEXT = date(2026, 1, 14)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "workspace"
        self.config = project.init(self.root, project.read(EX / "profile.json"))

    def response(self, key, rival, source="journal.example", **updates):
        row = {"url_from": f"https://{source}/research", "url_to": f"https://{rival}/",
               "anchor": "Article", "first_seen": "2025-12-01"}
        data = dict(endpoint_id=plan.LIST, call_id=key, cost_usd=0.000179,
                    status=200, body={"backlinks": [row]})
        path = self.tmp / (key + ".json")
        project.save(path, {"structuredContent": {**data, **updates}})
        return path

    def test_plan_lists_and_ceiling(self):
        args = ("studio.example", ["a.example", "b.example"], 3, 0, 0.000179)
        self.assertEqual(plan.plan(*args, "0.001073", "seranking")["calls"], [])
        calls = plan.plan(*args, "0.001074", "seranking")["calls"]
        self.assertEqual([c["params"]["target"] for c in calls], args[1])
        self.assertEqual(calls[0]["max_cost_usd"], 0.000537)

    def test_import_cost_and_history(self):
        files = [self.response("a", "alpha.example"), self.response("b", "beta.example")]
        dest = weekly_report.build(self.root, DAY, mcp=files, evidence=EX / "evidence.json")
        report = project.read(dest / "run.json")
        self.assertEqual(report["first_seen"], ["journal.example"])
        self.assertEqual(report["cost_usd"], "0.000358")
        self.assertTrue(report["candidates"][0]["eligible"])
        self.assertIn("gamma.example", report["coverage"]["missing_competitors"])
        with self.assertRaises(ValueError):
            weekly_report.build(self.root, NEXT, mcp=files)
        self.assertEqual(project.history(self.root), [dest])

    def test_disjoint_sample(self):
        files = [self.response("a", "alpha.example"), self.response("b", "beta.example", "x.example")]
        report = treg_import.load_calls(self.config, files)
        self.assertEqual(report["coverage"]["rows"], 2)
        self.assertEqual(report["coverage"]["source_hosts"], 2)
        self.assertEqual(report["candidates"], [])

    def test_intersection_envelope(self):
        body = project.read(EX / "gaps.json")["pairs"][0]["response"]
        path = self.response("df", "alpha.example", body=body, endpoint_id=plan.ENDPOINT)
        result = treg_import.load_calls(self.config, [path])
        self.assertEqual(result["coverage"]["pairs_observed"], 1)
        self.assertEqual(len(result["candidates"]), 2)

    def test_bad_receipts(self):
        for n, patch in enumerate([{"status": 402}, {"cost_usd": None}, {"cost_usd": -0.1},
                                   {"endpoint_id": "other"}, {"call_id": ""}]):
            path = self.response(str(n), "alpha.example", **patch)
            with self.assertRaises(ValueError):
                treg_import.load_calls(self.config, [path])
        path = self.response("dup", "alpha.example")
        with self.assertRaises(ValueError):
            treg_import.load_calls(self.config, [path, path])

    def test_carry_forward_and_suppress(self):
        options = {"gaps": EX / "gaps.json", "evidence": EX / "evidence.json"}
        first = weekly_report.build(self.root, DAY, **options)
        before = (first / "report.md").read_bytes()
        outreach_tracker.record(self.root, "journal.example", "draft", "2026-01-10")
        second = weekly_report.build(self.root, NEXT, **options)
        run = project.read(second / "run.json")
        self.assertFalse(run["first_seen"])
        self.assertTrue(run["candidates"][0]["suppressed"])
        self.assertFalse(run["candidates"][0]["eligible"])
        self.assertEqual(run["outreach"]["sent"], 0)
        self.assertEqual(run["outreach"]["drafts"], 1)
        with self.assertRaises(ValueError):
            weekly_report.build(self.root, DAY)
        self.assertEqual((first / "report.md").read_bytes(), before)

    def test_audit_history(self):
        other = self.tmp / "atlas"
        project.init(other, {**self.config, "site": "atlas.example"})
        snapshot = audit.audit(EX / "audit.json")
        snapshot["pages"] = snapshot["pages"][:1]
        for n, state in enumerate(["live", "unknown", "missing"]):
            page = snapshot["pages"][0]
            page.update(state=state, status=None if n == 1 else 200)
            if n:
                page.update(links=[])
            source = self.tmp / f"check{n}.json"
            project.save(source, snapshot)
            dest = weekly_report.build(other, date(2026, 1, n+1), audit=source)
            recheck = project.recheck(other, project.read(other / "config.json"))
            self.assertEqual(recheck["pages"], [{"url": page["url"], "prior_live": n != 2}])
            delta = project.read(dest / "run.json")["changes"]
            self.assertEqual(len(delta["lost"]), 2 if n == 2 else 0)
        self.assertIn("Missing without a prior link: 0", (dest / "report.md").read_text())

    def test_parent_opt_out(self):
        outreach_tracker.record(self.root, "press.example", "opt_out", DAY.isoformat())
        with self.assertRaises(ValueError):
            outreach_tracker.record(self.root, "news.press.example", "draft", NEXT.isoformat())

    def test_current_and_retained_links_suppress_outreach(self):
        page = {"url": "https://journal.example/article", "state": "live", "status": 200,
                "links": [{"href": "https://studio.example/", "anchor": "Studio", "rel": []}]}
        options = {"gaps": EX / "gaps.json", "evidence": EX / "evidence.json"}
        for day in (DAY, NEXT):
            source = self.tmp / (day.isoformat() + ".json")
            project.save(source, {"site": "studio.example", "pages": [page]})
            dest = weekly_report.build(self.root, day, audit=source, **options)
            row = project.read(dest / "run.json")["candidates"][0]
            self.assertTrue(row["suppressed"])
            self.assertFalse(row["eligible"])
            page.update(state="unknown", status=None, links=[])

    def test_optional_dr_screen(self):
        self.assertEqual(project.readiness({"moz_da": 90}), "unmeasured")
        with self.assertRaises(ValueError):
            project.readiness({"ahrefs_dr": 101})
        root = self.tmp / "grid"
        project.init(root, {**self.config, "ahrefs_dr": 20, "use_dr_grid": True})
        for n, dr in enumerate([None, 9, 18, 20, 61], 1):
            review = project.read(EX / "evidence.json")
            review["journal.example"]["ahrefs_dr"] = dr
            path = self.tmp / f"evidence{n}.json"
            project.save(path, review)
            dest = weekly_report.build(root, date(2026, 1, n), gaps=EX / "gaps.json", evidence=path)
            item = project.read(dest / "run.json")["candidates"][0]
            self.assertEqual(item["eligible"], dr in (18, 20))
            if item["eligible"]:
                self.assertEqual(item["format"], "citation" if dr == 18 else "contribution")

    def test_scope(self):
        with self.assertRaises(FileExistsError):
            project.init(self.root, self.config)
        with self.assertRaises(ValueError):
            project.validate({**self.config, "competitors": ["studio.example"]})
        path = self.tmp / "bad.json"
        project.save(path, audit.audit(EX / "audit.json"))
        with self.assertRaises(ValueError):
            weekly_report.build(self.root, DAY, audit=path)
        self.assertEqual(project.history(self.root), [])
