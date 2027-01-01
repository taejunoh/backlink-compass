"""Domain research with real local histories and controlled public responses."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import outreach_tracker, project, research


class IntegratedEvidence(TestCase):
    def test_ranking_alongside_listing_and_opt_out(self):
        with TemporaryDirectory() as temp:
            work = Path(temp)
            history = work / "profile"
            project.init(history, {"site": "studio.example", "keywords": ["design"]})
            listing = "https://directory.example/studio"
            article = "https://blog.example/guide"
            opted = "https://optout.example/story"
            outreach_tracker.directory(history, "directory.example", "published",
                                       "2026-01-01", url=listing, rel="nofollow")
            outreach_tracker.record(history, "optout.example", "opt_out", "2026-01-01")
            discovery = dict(brand="StudioApp", aliases=["STA"], repositories=["studio/editor"],
                             topics=["design"], competitors=["one.example", "two.example"],
                             sources=[opted, article, listing], directories=[listing])
            def fetch(url, site, response):
                self.assertIn(url, (listing, article))
                response["status"] = 200
                link = ('<a href="https://studio.example/">Studio App</a>' if url == listing else
                        '<article>STA design comparison <a href="https://one.example/">One</a>'
                        '<a href="https://two.example/">Two</a></article>')
                return '<html><body>' + link + '</body></html>'

            with patch.object(research.verify_links, "fetch", side_effect=fetch), \
                    patch.object(research.sitemaps, "fetch", side_effect=TimeoutError), \
                    patch.object(research.reclaim, "probe", return_value={
                        "status": 200, "url": "https://studio.example/", "state": "reachable"}):
                for lang in ("en", "ko"):
                    folder = work / lang
                    data = research.run("studio.example", discovery, folder, history=history, language=lang)
                    self.assertEqual(data["checked_urls"]["sources"], [listing, article])
                    self.assertEqual(data["opportunities"], [])
                    self.assertEqual(data["evidence"]["priority"], [article])
                    page = data["evidence"]["pages"][0]
                    self.assertTrue(page["overlap"])
                    self.assertEqual(page["components"]["mention"], 0)
                    self.assertEqual(page["asset"]["kind"], "comparison")
                    self.assertTrue(data["followup"]["listings"][0]["rel_changed"])
                    self.assertFalse(project.history(history))
                    page["score"] += 1
                    (folder/"research.json").write_text(json.dumps(data))
                    with self.assertRaisesRegex(ValueError, "score breakdown"):
                        research.verify_saved(folder)

    def test_nonstandard_live_status_does_not_abort_other_sources(self):
        def fetch(url, site, response):
            response["status"] = 999 if "limited" in url else 200
            return None if response["status"] == 999 else "<body>StudioApp is here</body>"

        with TemporaryDirectory() as temp, patch.object(research.verify_links, "fetch", side_effect=fetch), \
                patch.object(research.sitemaps, "fetch", side_effect=TimeoutError):
            data = research.run("studio.example", dict(brand="StudioApp",
                                sources=["https://limited.example/", "https://ok.example/"]), Path(temp)/"out")
            self.assertEqual(data["audit"]["pages"][0]["observed_status"], 999)
            self.assertEqual(data["mentions"]["counts"]["unknown"], 1)
            self.assertEqual(data["opportunities"], ["https://ok.example/"])
