"""Offline snapshots for citation, ranking and directory checks."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts import mentions, opportunity_evidence as oe


class Evidence(unittest.TestCase):
    def sample(self, contents, known=(), language="en", directories=()):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cache = root / "checks"
            cache.mkdir()
            items = []
            for i, text in enumerate(contents):
                name = f"{i}.html"
                (cache / name).write_text(f"<html><body>{text}</body></html>", encoding="utf-8")
                url = f"https://source{i}.example/article"
                items.append(dict(url=url, final_url=url, html=name, status=200))
            path = cache / "mentions.json"
            path.write_text(json.dumps(dict(site="ours.example", brand="Kit", pages=items)))
            result = dict(mentions=mentions.scan(path) if items else None, site="ours.example", checked_at="2027-01-01",
                          language=language)
            data = oe.analyze(result, dict(topics=["Python", "파이썬"], directories=list(directories)),
                              root, ["www.one.example", "two.example"], set(known))
            self.assertEqual(json.loads(json.dumps(data)), data)
            return data

    def test_contextual_overlap_with_subdomains_and_asset(self):
        data = self.sample([
            '<footer><a href="https://one.example">Directory</a></footer>',
            '<article>Python benchmark <a href="https://one.example/jobs">Jobs</a>'
            '<a href="https://blog.two.example/bench?token=secret">Data</a>'
            '<a href="https://www.one.example">Duplicate</a></article>',
            '<main>Kit <a href="https://two.example/" rel="ugc nofollow">Article</a></main>',
        ])
        first = data["pages"][0]
        self.assertTrue(first["overlap"])
        self.assertEqual(first["asset"]["kind"], "research")
        self.assertEqual(first["components"]["rivals"], 4)
        self.assertEqual(first["components"]["topic"], 2)
        self.assertNotIn("secret", json.dumps(data))
        self.assertEqual(data["pages"][1]["components"]["qualified"], -1)
        self.assertEqual(data["priority"], ["https://source1.example/article", "https://source2.example/article"])
        self.assertEqual(data["pages"][2]["state"], "review")
        report = "\n".join(oe.render(data, "en"))
        self.assertIn("AI citations and approvals are unverified", report)
        self.assertIn("Open Python dataset", report)

    def test_scope_challenge_hidden_and_prior_contact(self):
        ref = '<a href="https://one.example">Data</a>'
        data = self.sample([
            ref + '<a href="https://docs.ours.example/">link</a>',
            'No relevant content <section hidden>' + ref + '</section>'
            '<script>' + ref + '</script><a href="https://one.example.invalid">lookalike</a>',
            'Please wait',
            ref, 'Kit <a href="https://two.example/">link</a>',
        ], ["source3.example", "source4.example"])
        self.assertEqual(data["priority"], [])
        self.assertEqual(data["unknown"], ["https://source2.example/article"])
        self.assertEqual(sorted(p["state"] for p in data["pages"]), ["excluded", "excluded", "linked", "review"])

    def test_directory_claims_are_not_permissions(self):
        route = '<a href="/submit">Submit a tool</a>'
        data = self.sample([
            "Python Free listing. Sign in to submit. Links are nofollow. " + route,
            "Python Free plan. " + route,
            "Python Paid submission. " + route,
            "Python Free submission. Submissions closed. " + route,
            "Python Free listing and paid listing. " + route,
            "Python directory",
        ], directories=["https://source5.example/article"])
        self.assertEqual(data["priority"], ["https://source0.example/article"])
        rows = sorted(data["pages"], key=lambda row: row["url"])
        self.assertEqual([row["directory"]["fee"] for row in rows],
                         ["free", "unknown", "paid", "free", "mixed", "unknown"])
        self.assertEqual([row["state"] for row in rows],
                         ["candidate", "review", "blocked", "blocked", "review", "review"])
        self.assertEqual(rows[0]["directory"]["route"], "https://source0.example/submit")
        self.assertEqual(rows[0]["components"]["effort"], -1)
        self.assertIn("nofollow", rows[0]["directory"]["evidence"]["policy"])

    def test_korean_and_escaping(self):
        data = self.sample(['파이썬 비교 무료 등록. <a href="/submit">서비스 등록</a>'
                            '<a href="https://one.example">![bait](url)</a>'], language="ko")
        lines = "\n".join(oe.render(data, "ko"))
        self.assertIn("파이썬 선택 기준표", lines)
        self.assertIn("링크 정책 미확인", lines)
        self.assertIn("등록비 · 무료", lines)
        self.assertNotIn("![bait]", lines)

    def test_ambiguous_mention_alone_is_not_a_prospect(self):
        page = oe.assess(dict(final_url="https://journal.example/article", url="https://journal.example/article",
                              state="unlinked", ambiguous=True), "<p>Kit</p>", [], [], "ours.example",
                         set(), False, "en")
        self.assertEqual(page["state"], "review")
        self.assertEqual(page["components"]["mention"], 0)

    def test_no_evidence_no_claim(self):
        data = self.sample([])
        self.assertEqual(data["priority"], [])
        self.assertIn("No ranked leads", "\n".join(oe.render(data, "en")))
