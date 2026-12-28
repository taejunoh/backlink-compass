import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.prospects import merge
from scripts.score_prospects import from_csv, score

ROOT = Path(__file__).resolve().parents[1]
RIVALS = ["alpha.example", "beta.example", "gamma.example"]


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.report = merge(json.loads((ROOT / "examples/gaps.json").read_text()))
        self.review = {"verified": True, "source_url": "https://www.tools.example/list",
                       "target_url": "https://docs.alpha.example/a", "relevant": True,
                       "reader_benefit": "Adds a dated comparison of accepted file formats."}

    def test_prioritize_verified_and_cap_distinct_rivals(self):
        self.report["candidates"][1]["competitors"].append("alpha.example")
        rows = score(self.report, {"Tools.Example.": self.review})
        self.assertEqual([(r["domain"], r["score"], r["eligible"]) for r in rows],
                         [("tools.example", 90, True), ("journal.example", 30, False)])
        self.assertTrue(rows[0]["reasons"])
        self.assertNotIn("score", self.report["candidates"][0])

    def test_no_guessing(self):
        for key in self.review:
            with self.subTest(key=key):
                review = dict(self.review)
                del review[key]
                self.assertFalse(any(r["eligible"] for r in score(
                    self.report, {"tools.example": review})))

    def test_exclusion_overrides_points(self):
        for key in ("paid", "farm", "opt_out", "already_linked", "relevant"):
            with self.subTest(key=key):
                rows = score(self.report, {"tools.example": {**self.review, key: key != "relevant"}})
                self.assertEqual(rows[-1]["score"], 0)
                self.assertFalse(rows[-1]["eligible"])
                self.assertIn("excluded", rows[-1]["reasons"][-1])

    def test_reject_mismatched_evidence(self):
        for key, value in (("source_url", "https://tools.example.evil.net"),
                           ("target_url", "https://notalpha.example"),
                           ("target_url", "https://alpha.example@beta.example"),
                           ("target_url", "file:///tmp/alpha.example"),
                           ("verified", "false"), ("paid", 0)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                score(self.report, {"tools.example": {**self.review, key: value}})


class CsvTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.files = [self.folder / f"{i}.csv" for i in range(2)]
        for rival, path in zip(RIVALS, self.files):
            path.write_text("source_url,target_url,anchor\n" + "".join(
                f'https://{host}/text,https://{rival}/page,"A, B"\n'
                for host in ["WWW.Host.Example", "host.example", "prior.example",
                             "existing.example", "news.alpha.example", "own.example"]),
                encoding="utf-8-sig")

    def test_import_and_late_existing_link(self):
        with self.files[1].open("a") as f:
            f.write("https://prior.example/source,https://own.example/page,own\n")
        result = from_csv("own.example", RIVALS, ["existing.example"], self.files)
        candidate, = result["candidates"]
        self.assertEqual(candidate["domain"], "host.example")
        self.assertEqual(candidate["observed_pairs"], [RIVALS[:2]])
        self.assertEqual(result["coverage"]["missing_competitors"], ["gamma.example"])
        self.assertEqual(len(candidate["observations"]), 4)
        self.assertEqual(candidate["observations"][0]["anchor"], "A, B")
        self.assertFalse(score(result)[0]["eligible"])

    def test_reject_unknown_target_or_columns(self):
        for data in ["source,target\n", "source_url,target_url\nhttps://h.example,https://other.example\n",
                     "source_url,target_url\nhttps://h.example\n"]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.files[0].write_text(data)
                from_csv("own.example", RIVALS, [], self.files)

    def test_cli_single_rival(self):
        run = subprocess.run([sys.executable, "-B", ROOT / "scripts/score_prospects.py",
                              "--csv", self.files[0], "--site", "own.example",
                              "--competitors", RIVALS[0]], check=True, text=True, capture_output=True)
        result = json.loads(run.stdout)
        self.assertEqual(result["coverage"]["pairs_expected"], 0)
        self.assertEqual(result["candidates"][0]["score"], 10)


if __name__ == "__main__":
    unittest.main()
