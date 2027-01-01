"""Offline directory monitoring and opted-in cross-project comparisons."""
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

from scripts import followup, outreach_tracker as tracker, project, weekly_report


SITE = "studio.example"
URL = "https://catalog.example/app"
DAY = "2026-08-01"


def page(url=URL, state="live", rel=()):
    link = dict(href="https://studio.example/start", anchor="Studio", rel=list(rel))
    return dict(url=url, final_url=url, state=state, links=[link] if state == "live" else [],
                status={"unknown": 503, "gone": 404}.get(state, 200))


class Followup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.root = self.folder / "studio"
        self.peer = self.folder / "peer-private"
        project.init(self.root, {"site": SITE, "keywords": ["calendar", "hidden"]})
        project.init(self.peer, {"site": "peer.example"})
        self.data = dict(site=SITE, checked_at="2026-08-31T15:02:03Z", audit=None)

    def current(self, *pages, peers=()):
        self.data["audit"] = {"site": SITE, "pages": list(pages)}
        return followup.analyze(self.data, self.root, peers, self.folder)

    def save(self, day, *pages):
        filename = self.folder / (day + ".json")
        project.save(filename, dict(site=SITE, pages=list(pages)))
        weekly_report.build(self.root, date.fromisoformat(day), audit=filename)

    def test_listing_lifecycle_and_uncertainty(self):
        tracker.directory(self.root, "catalog.example", "pending", DAY)
        self.assertEqual(followup.sources(self.root, [], SITE), [])
        self.assertEqual(self.current()["listings"][0]["status"], "pending")
        tracker.directory(self.root, "catalog.example", "published", DAY, url=URL, rel="")
        self.assertEqual(followup.sources(self.root, [], SITE), [URL])
        changed = self.current(page(rel=["ugc"]))
        self.assertTrue(changed["listings"][0]["rel_changed"])
        self.assertIn("rel 변경", "\n".join(followup.render(changed, "ko")))
        self.assertIn("rel changed", "\n".join(followup.render(changed, "en")))
        for state, expected in (("missing", "lost"), ("gone", "gone"), ("unknown", "unknown")):
            self.assertEqual(self.current(page(state=state))["listings"][0]["check"], expected)
        self.assertEqual(self.current()["listings"][0]["check"], "not_checked")
        alt = page(state="missing")
        alt["alternate_links"] = [{"href": "https://www.studio.example/"}]
        self.assertEqual(self.current(alt)["listings"][0]["check"], "alternate")
        tracker.record(self.root, "catalog.example", "opt_out", DAY)
        self.assertEqual(followup.sources(self.root, [], SITE), [])

    def test_published_alone_does_not_prove_a_previous_link(self):
        tracker.directory(self.root, "catalog.example", "published", DAY, url=URL)
        self.assertEqual(self.current(page(state="missing"))["listings"][0]["check"], "missing")
        self.save(DAY, page())
        self.assertEqual(self.current(page(state="missing"))["listings"][0]["check"], "lost")

    def test_cross_project_requires_explicit_scope_and_evidence(self):
        tracker.directory(self.peer, "catalog.example", "published", DAY, url=URL)
        tracker.directory(self.peer, "pending.example", "pending", DAY)
        tracker.record(self.peer, "private.example", "draft", DAY)
        with self.assertRaises(ValueError):
            followup.sources(None, [self.peer], SITE)
        self.assertEqual(followup.sources(self.root, [], SITE), [])
        self.assertEqual(followup.sources(self.root, [self.peer], SITE), [URL])
        p = page(state="missing")
        p["replay"] = "001.json"
        checks = self.folder / "checks"
        checks.mkdir()
        project.save(checks / p["replay"], {"pages": [{"html": "001.html"}]})
        (checks / "001.html").write_text('<body>Calendar listings<script>hidden</script><a href="https://peer.example/">Peer</a></body>')
        result = self.current(p, peers=[self.peer])
        self.assertEqual(result["reuse"][0]["matches"], ["calendar"])
        self.assertEqual(result["reuse"][0]["fit"], "review")
        self.assertNotIn("private", json.dumps(result))
        self.assertNotIn("peer.example", json.dumps(result))
        (checks / "001.html").write_text("<body>Calendar listings</body>")
        missing = self.current(p, peers=[self.peer])["reuse"][0]
        self.assertEqual(missing["fit"], "unconfirmed")
        self.assertIs(missing["peer_link_observed"], False)
        self.assertEqual(self.current(page(), peers=[self.peer])["reuse"], [])
        p["final_url"] = "https://external.example/"
        self.assertEqual(self.current(p, peers=[self.peer])["reuse"][0]["fit"], "unconfirmed")
        tracker.record(self.root, "catalog.example", "opt_out", DAY)
        self.assertEqual(followup.sources(self.root, [self.peer], SITE), [])

    def test_same_source_comparison_preserves_gaps_and_uses_actual_dates(self):
        a, b, c = URL + "/a", URL + "/b", URL + "/c"
        self.save(DAY, page(), page(a), page(b))
        self.save("2026-08-16", page(state="missing"))
        self.save("2026-08-24", page(rel=["sponsored"]), page(c))
        current = self.current(page(), page(a, "unknown"), page(c, "gone"))
        week, fortnight, month = current["windows"]
        self.assertEqual([r["elapsed_days"] for r in current["windows"]], [7, 15, 30])
        self.assertEqual(len(week["changed"]), 1)
        self.assertEqual(week["gone"], [c])
        self.assertEqual(len(fortnight["new"]), 1)
        self.assertEqual((month["matched"], month["unavailable"], month["omitted"]), (1, 1, 1))
        self.assertEqual(month["lost"], [])
        self.assertEqual(len(project.history(self.root)), 3)
        self.assertIn("15 days ago", "\n".join(followup.render(current, "en")))
        self.assertEqual(self.current(page(state="unknown"))["windows"][0]["status"], "no_overlap")

    def test_no_history_is_not_zero_performance(self):
        result = followup.analyze(self.data, None, [], self.folder)
        self.assertTrue(all(r["status"] == "no_baseline" for r in result["windows"]))
        self.assertIn("No project selected", "\n".join(followup.render(result, "en")))
