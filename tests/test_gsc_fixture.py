"""Synthetic export tests. No Google credentials, real account data or DNS."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import gsc, gsc_fixture

ROOT = Path(__file__).resolve().parents[1]
SITE = "sensitive.example"
SOURCE = "https://publisher.example/name?token=private"
TARGET = "https://sensitive.example/secret"


@patch("socket.getaddrinfo", side_effect=AssertionError("unexpected DNS"))
class FixtureTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.raw = self.root / "confidential.csv"
        self.out = self.root / "fixture.csv"

    def test_drilldown_redaction_and_repeated_rows(self, dns):
        raw = ("링크 페이지;대상 URL(다른 경우);비공개\n"
               f"{SOURCE};{TARGET};=unsafe\n{SOURCE};{TARGET};private\n"
               f"{SOURCE}2;;secret\n")
        self.raw.write_text(raw, encoding="utf-8-sig")
        summary = gsc_fixture.convert(SITE, self.raw, self.out)
        self.assertEqual(summary["rows"], 3)
        content = self.out.read_text(encoding="utf-8-sig")
        self.assertTrue(content.startswith("링크 페이지;대상 URL(다른 경우);"))
        for term in ("비공개", "unsafe", "secret", "private", "sensitive", "publisher.", "token"):
            self.assertNotIn(term, content + json.dumps(summary))
        parsed = gsc.load("site.example", [self.out])
        self.assertEqual(len(parsed["links"]), 1)
        self.assertEqual(parsed["coverage"]["unpaired_sources"], 1)
        other = self.root / "again.csv"
        gsc_fixture.convert(SITE, self.raw, other)
        self.assertEqual(self.out.read_bytes(), other.read_bytes())
        self.assertEqual(self.raw.read_text(encoding="utf-8-sig"), raw)

    def test_summary_counts_and_generic_urls(self, dns):
        for index, raw in enumerate([
                "사이트,링크 페이지,대상 페이지\npublisher.example,4357,375\n",
                f'대상 페이지,수신 링크,링크 사이트\n{TARGET},"9,876",39\n{TARGET}2,65,58\n',
                f"URL\tDate\n{SOURCE}\t2024-12-14\n{TARGET}\t2025-06-30\n"]):
            out = self.root / f"out-{index}.csv"
            self.raw.write_text(raw)
            gsc_fixture.convert(SITE, self.raw, out)
            self.assertEqual(gsc.load(SITE, [self.raw])["coverage"],
                             gsc.load("site.example", [out])["coverage"])
            for term in ("4357", "375", "9,876", "2024", "publisher.", "sensitive"):
                self.assertNotIn(term, out.read_text())
            if index == 1:
                values = list(gsc.load("site.example", [out])["incoming_links"].values())
                self.assertGreater(values[0], values[1])

    def test_cli_only_emits_summary_and_refuses_existing_output(self, dns):
        args = [sys.executable, "-B", ROOT / "scripts/gsc_fixture.py", "--site", SITE,
                self.raw, "--output", self.out]
        self.raw.write_text(f"Linking page\n{SOURCE}\n")
        run = subprocess.run(args, text=True, capture_output=True, check=True)
        self.assertEqual(json.loads(run.stdout)["rows"], 1)
        self.assertNotIn(SOURCE, run.stdout + run.stderr)
        original = self.out.read_bytes()
        self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
        self.assertEqual(self.out.read_bytes(), original)
        self.raw.write_text(f"Target URL\n{SOURCE}\n")
        args[-1] = self.root / "failure.csv"
        fail = subprocess.run(args, text=True, capture_output=True)
        self.assertNotEqual(fail.returncode, 0)
        self.assertFalse(args[-1].exists())
        for term in ("confidential", "sensitive", "publisher", "private"):
            self.assertNotIn(term, fail.stdout + fail.stderr)

    def test_round_trip_failure_never_publishes(self, dns):
        self.raw.write_text(f"Linking page\n{SOURCE}\n")
        with patch.object(gsc, "load", side_effect=[gsc.load(SITE, [self.raw]), gsc.load(SITE, [self.raw])]):
            with self.assertRaises(ValueError):
                gsc_fixture.convert(SITE, self.raw, self.out)
        self.assertFalse(self.out.exists())
