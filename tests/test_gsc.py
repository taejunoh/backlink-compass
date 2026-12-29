import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.gsc import load


ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples/gsc.csv"
SITE = "studio.example"
SOURCE = "https://news.example/tips"
TARGET = "https://studio.example/tool"


class GscTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def csv(self, text, name="data.csv"):
        path = self.root / name
        path.write_text(text, encoding="utf-8-sig")
        return path

    def test_example_uses_only_known_targets(self):
        result = load(SITE, [EX])
        self.assertEqual(result["rows"], 3)
        self.assertEqual(result["existing"], ["journal.example", "press.example"])
        self.assertEqual(len(result["links"]), 2)
        self.assertEqual(result["coverage"]["unpaired_sources"], 1)
        self.assertEqual(result["manifest"]["pages"], [{"url": s} for s in result["sources"]])
        actual = load(SITE, [EX], TARGET)
        self.assertEqual(len(actual["links"]), 3)
        self.assertEqual(actual["links"][-1]["target_url"], TARGET)
        self.assertIn("https://studio.example/old-checklist", actual["targets"])

    def test_korean_drilldown_and_alternate_delimiters(self):
        for sep in (",", "\t", ";"):
            path = self.csv(f"링크를 포함한 페이지{sep}대상 URL(다른 경우)\n"
                            f"{SOURCE}{sep}{TARGET}\n{SOURCE}{sep}{TARGET}\n")
            result = load(SITE, [path])
            self.assertEqual(result["links"], [{"source_url": SOURCE, "target_url": TARGET}])
            self.assertEqual(result["coverage"]["paired_rows"], 2)

    def test_separate_lists_never_invent_pairs(self):
        paths = [self.csv(f"Links,Discovered date\n{SOURCE},2026-02-11\n"),
                 self.csv(f"Target page,Incoming links,Linking sites\n{TARGET},5,2\n", "b.csv"),
                 self.csv("Site,Linking pages,Target pages\nWWW.Blog.Example,7,4\n", "c.csv")]
        result = load(SITE, paths)
        self.assertEqual(result["targets"], [TARGET])
        self.assertEqual(result["sources"], [SOURCE])
        self.assertEqual(result["existing"], ["blog.example", "news.example"])
        self.assertEqual(result["links"], [])
        self.assertEqual(result["coverage"]["unpaired_targets"], 1)
        with self.assertRaises(ValueError):
            load(SITE, paths, TARGET)

    def test_localized_summary_counts(self):
        files = [self.csv("사이트,링크 페이지,대상 페이지\nnews.example,150,20\n"),
                 self.csv(f'대상 페이지,수신 링크,링크 사이트\n{TARGET},345,"1,002"\n', "b.csv")]
        result = load(SITE, files)
        self.assertEqual(result["existing"], ["news.example"])
        self.assertEqual(result["targets"], [TARGET])
        self.assertEqual(result["sources"], [])

    def test_ambiguous_or_invalid_inputs(self):
        for value in (f"Linking page\n{TARGET}", f"Target page\n{SOURCE}",
                      "Site\n=CMD()", "Target page\nhttps://studio.example.evil.example/x",
                      "Source URL\nhttps://token@news.example/a", "Source URL\nfile:///tmp/data",
                      "Linking page\nhttps://news.example/path,1", "Anchor text\nnot a URL",
                      "Site\nhttps://foo.example/embedded", f"Target page,Target URL\n{TARGET},{TARGET}"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                load(SITE, [self.csv(value)])
        with self.assertRaises(ValueError):
            load(SITE, [EX], SOURCE)

    def test_cli_create_only(self):
        out = self.root / "verify.json"
        cmd = [sys.executable, "-B", ROOT / "scripts/gsc.py", "--site", SITE, EX, "--manifest", out]
        proc = subprocess.run(cmd, cwd=self.root, capture_output=True, check=True)
        self.assertEqual(json.loads(out.read_text()), json.loads(proc.stdout)["manifest"])
        self.assertNotEqual(subprocess.run(cmd, cwd=self.root, capture_output=True).returncode, 0)
        self.assertEqual(json.loads(out.read_text()), json.loads(proc.stdout)["manifest"])
