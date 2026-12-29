"""Search Console history, current observations and HTTP checks remain distinct."""
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import gsc, project, reclaim, weekly_report

SITE = "studio.example"
SOURCE = "https://journal.example/post"
OLD = "https://studio.example/aaa"
NEW = "https://studio.example/zzz"


def observed(state="live", *urls):
    return {"site": SITE, "pages": [
        {"url": SOURCE, "state": state, "status": 200 if state != "unknown" else 403,
         "links": [dict(href=url, rel=[], anchor="Read") for url in urls]}]}


class PairTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.imported = self.load(f"Linking page,Target page\n{SOURCE},{OLD}\n")

    def load(self, csv):
        path = self.root / "links.csv"
        path.write_text(csv, encoding="utf-8")
        return gsc.load(SITE, [path])

    def test_rank_english_and_korean_counts_without_inventing_sources(self):
        for header in ("Target page,Incoming links", "대상 페이지,수신 링크"):
            imported = self.load(f'{header}\n{OLD},1\n{NEW},600\n{NEW},500\n')
            report = reclaim.check(imported, statuses={OLD: 404, NEW: 410})
            self.assertEqual(imported["incoming_links"], {OLD: 1, NEW: 600})
            self.assertEqual([row["url"] for row in report["destinations"]], [NEW, OLD])
            self.assertEqual(report["destinations"][0]["sources"], [])
            self.assertEqual(report["pair_checks"], [])
        grouped = self.load(f'대상 페이지,수신 링크,링크 사이트\n{NEW},"1,250",41\n')
        self.assertEqual(grouped["incoming_links"], {NEW: 1250})
        with self.assertRaises(ValueError):
            self.load(f'Target page,Incoming links\n{NEW},"1,25"\n')

    def test_original_pair_replaced_before_first_audit(self):
        result = reclaim.check(self.imported, statuses={OLD: 404, NEW: 200},
                               audit_report=observed("live", NEW))
        self.assertEqual(result["pair_checks"], [
            dict(source_url=SOURCE, target_url=OLD, state="changed", current_targets=[NEW])])
        dead, live = result["destinations"]
        self.assertEqual(dead["sources"], [])
        self.assertEqual(live["confirmed_sources"], [SOURCE])

    def test_unknown_missing_and_confirmed(self):
        for audit, state in [(observed("unknown"), "unknown"), (observed("missing"), "missing"),
                             (observed("live", OLD + "#one", NEW), "confirmed"),
                             (observed("live", OLD + "?edition=2"), "changed"),
                             ({"site": SITE, "pages": []}, "unknown")]:
            result = reclaim.check(self.imported, statuses={}, audit_report=audit)
            self.assertEqual(result["pair_checks"][0]["state"], state)
            row = next(r for r in result["destinations"] if r["url"] == OLD)
            self.assertEqual(bool(row["confirmed_sources"]), state == "confirmed")
            self.assertEqual(bool(row["sources"]), state in ("confirmed", "unknown"))
        with self.assertRaises(ValueError):
            reclaim.check(self.imported, statuses={}, audit_report={"site": "other.example"})

    def test_probe_selection_does_not_limit_pair_evidence(self):
        imported = {**self.imported, "targets": [OLD + str(i) for i in range(101)]}
        imported["targets"].append("https://studio.example:8080/omitted")
        with patch("scripts.reclaim.probe", return_value={"state": "reachable", "url": NEW}) as probe:
            result = reclaim.check(imported, live=True, audit_report=observed("live", NEW),
                                   probe_urls=[NEW + "#anchor"])
            self.assertEqual(result["pair_checks"][0]["state"], "changed")
            self.assertEqual(len(result["destinations"]), 1)
            self.assertEqual(reclaim.check(imported, live=True, probe_urls=[])["destinations"], [])
            with self.assertRaises(ValueError):
                reclaim.check(imported, live=True, probe_urls=[NEW])
            probe.assert_called_once_with(NEW, SITE)

    def test_source_only_import_with_audit(self):
        imported = self.load(f"Links\n{SOURCE}\n")
        result = reclaim.check(imported, statuses={}, audit_report=observed("live", NEW))
        self.assertEqual(result["destinations"][0]["confirmed_sources"], [SOURCE])
        self.assertEqual(result["pair_checks"], [])

    def test_weekly_reconciles_independent_inputs(self):
        root = self.root / "private"
        project.init(root, {"site": SITE})
        inputs = dict(gsc=self.imported, recovery=reclaim.check(self.imported, statuses={OLD: 410}),
                      audit=observed("live", NEW))
        paths = {name: root / (name + ".json") for name in inputs}
        for key, value in inputs.items():
            project.save(paths[key], value)
        dest = weekly_report.build(root, date(2026, 5, 1), **paths)
        report = (dest / "report.md").read_text()
        self.assertIn("1 changed", report)
        self.assertIn(f"Previously {OLD} · Now {NEW}", report)
        self.assertIn("Known referring pages: 0", report)
