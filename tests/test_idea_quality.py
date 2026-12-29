"""Bilingual synthetic controls for the same suggestions used in the report."""
import json
from pathlib import Path
import unittest

from scripts import ideas, research


SPEC = Path(__file__).resolve().parents[1] / "examples" / "idea-quality.json"


class IdeaQualityTests(unittest.TestCase):
    def test_relevance_and_evidence_controls(self):
        for case in json.loads(SPEC.read_text(encoding="utf-8"))["cases"]:
            with self.subTest(case=case["id"]):
                data = json.loads(case["prompt"])
                if "brief" in data:
                    data["briefs"] = [data["brief"]]
                rows = research.opportunities(data, [data["url"]], [], None, data["language"])
                decision = "skip"
                if rows:
                    row = rows[0]
                    decision = "page" if row["basis"] == "page" else "path:" + row["kind"]
                    self.assertEqual(row["source_url"], data["url"])
                    for field in ("title", "input", "output", "effort", "value", "test"):
                        self.assertTrue(row[field].strip())
                self.assertEqual(decision, case["exact"])

    def test_multiple_topics_and_percent_encoding(self):
        url = "https://alpha.example/tools/%EC%BD%94%ED%8B%80%EB%A6%B0"
        self.assertFalse(ideas.relevant(url, ["파이썬"]))
        self.assertTrue(ideas.relevant(url, ["Python", "Kotlin"]))
        self.assertTrue(ideas.relevant(url, []))
        self.assertTrue(ideas.relevant("https://alpha.example/guide/javascript", ["자바스크립트"]))
        self.assertFalse(ideas.relevant("https://alpha.example/guide/javascript", ["Java"]))
