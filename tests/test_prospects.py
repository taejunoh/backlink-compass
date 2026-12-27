import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.prospects import domain, merge

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "gaps.json"


class ProspectTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(DEMO.read_text(encoding="utf-8"))
        self.pair = self.data["pairs"][0]
        self.task = self.pair["response"]["tasks"][0]
        self.page = self.task["result"][0]

    def test_demo_cli(self):
        run = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/prospects.py"),
                              str(DEMO)], text=True, capture_output=True, check=True)
        report = json.loads(run.stdout)
        self.assertEqual(report["coverage"]["pairs_observed"], 3)
        self.assertEqual([(r["domain"], len(r["competitors"])) for r in report["candidates"]],
                         [("journal.example", 3), ("tools.example", 2)])

    def test_partial_coverage_and_no_inferred_pair(self):
        self.data["pairs"].pop()
        self.page["total_count"] = 100
        self.task["data"].pop("exclude_targets")
        result = merge(self.data)
        self.assertEqual(len(result["candidates"][0]["observed_pairs"]), 2)
        self.assertEqual(result["coverage"]["missing_pairs"], [["beta.example", "gamma.example"]])
        page = result["coverage"]["pages"][0]
        self.assertEqual((page["returned"], page["total"]), (3, 100))
        self.assertFalse(page["site_excluded_in_request"])

    def test_duplicate_pages_are_idempotent(self):
        self.data["pairs"].append(copy.deepcopy(self.pair))
        self.assertEqual(len(merge(self.data)["candidates"][0]["observed_pairs"]), 3)

    def test_subdomain_and_suffix_boundaries(self):
        self.data["pairs"] = [self.pair]
        for item, host in zip(self.page["items"],
                              ["blog.studio.example", "a.beta.example", "notexisting.example"]):
            for record in item["domain_intersection"].values():
                record["target"] = host
        self.assertEqual([c["domain"] for c in merge(self.data)["candidates"]],
                         ["notexisting.example"])

    def test_lost_or_zero_backlinks_removed(self):
        self.data["pairs"] = [self.pair]
        self.page["items"][0]["domain_intersection"]["1"]["lost_date"] = "2025-02-02"
        self.page["items"][1]["domain_intersection"]["2"]["backlinks"] = 0
        self.assertEqual(merge(self.data)["candidates"], [])

    def test_empty_page(self):
        self.data["pairs"] = [self.pair]
        self.page.update(total_count=0, items_count=0, items=None)
        self.assertEqual(merge(self.data)["candidates"], [])

    def test_bad_responses_rejected(self):
        cases = [(self.pair["response"], "tasks_error", 1),
                 (self.task, "status_code", 40101),
                 (self.page, "items_count", 5),
                 (self.page["items"][0]["domain_intersection"]["2"], "target", "other.example"),
                 (self.pair, "targets", ["beta.example", "gamma.example"]),
                 (self.data, "competitors", ["beta.example", "WWW.beta.example"])]
        for obj, key, invalid in cases:
            with self.subTest(key=key):
                old = obj[key]
                obj[key] = invalid
                with self.assertRaises(ValueError):
                    merge(self.data)
                obj[key] = old

    def test_domain_normalization(self):
        self.assertEqual(domain("WWW.BÜCHER.Example."), "xn--bcher-kva.example")
        for value in ("foo", "127.0.0.1", "foo.example/path", "https://foo.example",
                      "foo@example.com", "a.example:443"):
            with self.assertRaises(ValueError):
                domain(value)
