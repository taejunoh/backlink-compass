"""A directory listing is evidence, not a message or a confirmed backlink."""
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts import outreach_tracker as tracker


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.day = "2026-05-31"
        self.url = "https://www.catalog.example/app/one"

    def add(self, state, **kwargs):
        return tracker.directory(self.root, "catalog.example", state, self.day, **kwargs)

    def test_history_is_private_per_product_and_suppresses_repeat_approaches(self):
        self.assertEqual(tracker.directories(self.root), [])
        self.assertFalse((self.root / "outreach.sqlite3").exists())
        self.add("unknown")
        self.assertEqual(tracker.blocked(self.root), {"catalog.example"})
        for state in ("unknown", "pending"):
            if state == "pending":
                self.add(state)
            with self.assertRaises(ValueError):
                tracker.directory(self.root, "WWW.CATALOG.EXAMPLE.", state, self.day)
        with self.assertRaises(ValueError):
            tracker.record(self.root, "catalog.example", "draft", self.day)
        self.add("published", url=self.url, rel="noopener nofollow NOFOLLOW")
        with self.assertRaises(ValueError):
            self.add("published", url=self.url, rel="nofollow noopener")
        with self.assertRaises(ValueError):
            self.add("pending")
        rows = tracker.directories(self.root)
        self.assertEqual([r["status"] for r in rows], ["unknown", "pending", "published"])
        self.assertEqual(rows[-1]["rel"], ["nofollow", "noopener"])
        self.assertIsNone(rows[0]["rel"])
        self.assertFalse(tracker.summary(self.root, self.day, self.day)["recorded"])
        other = self.root / "another-product"
        other.mkdir()
        tracker.directory(other, "catalog.example", "pending", self.day)
        self.assertEqual(len(tracker.directories(other)), 1)

    def test_old_database_with_opt_out(self):
        with sqlite3.connect(self.root / "outreach.sqlite3") as db:
            db.execute("CREATE TABLE events (domain TEXT, event TEXT, day TEXT)")
            db.execute("INSERT INTO events VALUES ('example.org', 'opt_out', '2026-05-01')")
        self.assertEqual(tracker.directories(self.root), [])
        self.assertEqual(tracker.blocked(self.root), {"example.org"})
        for host in ["example.org", "blog.example.org"]:
            with self.assertRaises(ValueError):
                tracker.directory(self.root, host, "pending", self.day)
        self.add("pending")
        with self.assertRaises(ValueError):
            tracker.directory(self.root, "catalog.example", "published", "2026-05-30", url=self.url)
        self.assertEqual(len(tracker.directories(self.root)), 1)

    def test_no_private_urls_or_unsupported_evidence(self):
        for url in [None, "https://catalog.example.evil/app", self.url+"?key=secret", self.url+"#token",
                    "https://user@catalog.example/app", "https://catalog.example:443/app"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.add("published", url=url)
        with self.assertRaises(ValueError):
            self.add("pending", rel="nofollow")
        with self.assertRaises(ValueError):
            self.add("published", url=self.url, rel="mailto:user@example.org")
        self.add("published", url=self.url)
        self.assertIsNone(tracker.directories(self.root)[0]["rel"])
        self.add("published", url=self.url, rel="")
        self.assertEqual(tracker.directories(self.root)[1]["rel"], [])
