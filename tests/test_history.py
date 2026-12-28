from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from scripts.audit import audit
from scripts.compare_snapshots import compare
from scripts.outreach_tracker import blocked, history, record, summary


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.old = audit(Path(__file__).resolve().parents[1] / "examples/audit.json")
        self.old["pages"] = self.old["pages"][:1]
        self.current = deepcopy(self.old)
        self.page = self.current["pages"][0]

    def test_first_run(self):
        report = compare(None, self.current)
        self.assertEqual(len(report["new"]), 2)
        self.assertEqual(compare(report, self.current)["new"], [])

    def test_target_changes_even_when_source_remains_live(self):
        self.page["links"][0]["href"] = "https://atlas.example/new"
        self.page["links"][1].update(anchor="maps", rel=["sponsored"])
        result = compare(self.old, self.current)
        self.assertEqual(result["new"][0]["href"], "https://atlas.example/new")
        self.assertEqual(result["lost"][0]["href"], "https://atlas.example/")
        self.assertEqual(result["changed"][0]["after"], [{"anchor": "maps", "rel": ["sponsored"]}])

    def test_order_is_irrelevant(self):
        self.page["links"][1]["rel"].reverse()
        self.page["links"].reverse()
        self.assertFalse(compare(self.old, self.current)["changed"])

    def test_unknown_and_omitted_retain_evidence(self):
        self.page.update(state="unknown", status=None, links=[])
        first = compare(self.old, self.current)
        self.assertEqual(first["unknown"], [self.page["url"]])
        self.assertFalse(first["lost"])
        second = compare(first, {"site": "atlas.example", "pages": []})
        self.assertEqual(second["omitted"], [self.page["url"]])
        self.assertFalse(second["lost"])
        self.page.update(state="missing", status=200)
        third = compare(second["baseline"], self.current)
        self.assertEqual(len(third["lost"]), 2)
        self.assertFalse(compare(third, self.current)["lost"])

    def test_gone_is_a_page_status(self):
        self.page.update(state="gone", status=410, links=[])
        result = compare(self.old, self.current)
        self.assertEqual(result["gone"], [self.page["url"]])
        self.assertFalse(result["lost"])

    def test_invalid_input(self):
        for item in ({"site": "wrong.example", "pages": []},
                     {"site": "atlas.example", "pages": [self.page, self.page]}):
            with self.assertRaises(ValueError):
                compare(item, self.current)
        self.page.update(state="lost", status=503, links=[])
        with self.assertRaises(ValueError):
            compare(self.old, self.current)


class OutreachTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.first = "2026-01-01"
        self.last = "2026-01-07"

    def test_read_does_not_create_database(self):
        self.assertFalse(summary(self.root, self.first, self.last)["recorded"])
        self.assertFalse(blocked(self.root))
        self.assertFalse(history(self.root))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_ledger(self):
        record(self.root, "WWW.a.example.", "draft", self.first)
        with self.assertRaises(ValueError):
            record(self.root, "a.example", "draft", self.last)
        self.assertEqual(summary(self.root, self.first, self.last)["sent"], 0)
        record(self.root, "a.example", "sent", self.first)
        with self.assertRaises(ValueError):
            record(self.root, "a.example", "sent", self.last)
        record(self.root, "a.example", "replied", self.last)
        record(self.root, "b.example", "sent", "2026-01-08")
        self.assertEqual(summary(self.root, self.first, self.last),
                         dict(recorded=True, drafts=1, sent=1, replies=1, opt_outs=0))
        self.assertEqual(blocked(self.root), {"a.example", "b.example"})
        self.assertEqual(len(history(self.root)), 4)
        self.assertEqual((self.root / "outreach.sqlite3").stat().st_mode & 0o077, 0)

    def test_refusal_blocks_contact(self):
        record(self.root, "a.example", "opt_out", self.first)
        for event in ("draft", "sent", "replied"):
            with self.assertRaises(ValueError):
                record(self.root, "www.A.EXAMPLE", event, self.last)
        self.assertEqual(blocked(self.root), {"a.example"})

    def test_invalid_history(self):
        with self.assertRaises(ValueError):
            record(self.root, "a.example", "replied", self.first)
        self.assertFalse(summary(self.root, self.first, self.last)["recorded"])
        record(self.root, "a.example", "draft", self.last)
        with self.assertRaises(ValueError):
            record(self.root, "a.example", "sent", self.first)
        with self.assertRaises(ValueError):
            summary(self.root, self.last, self.first)
        with self.assertRaises(ValueError):
            record(self.root, "b.example", "draft", "2026-02-30")

    def test_no_symlink(self):
        (self.root / "outreach.sqlite3").symlink_to(self.root / "other")
        with self.assertRaises(ValueError):
            record(self.root, "a.example", "sent", self.first)
