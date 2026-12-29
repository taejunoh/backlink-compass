import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import mentions


class MentionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.manifest = self.root / "input.json"
        self.url = "https://editor.example/story"
        self.data = {"site": "www.studio.example", "brand": "Studio Kit",
                     "aliases": ["StudioKit", "스튜디오 키트"], "domains": ["studio-alt.example"],
                     "pages": [{"url": self.url, "html": "story.html", "status": 200}]}

    def run_scan(self, text, **kwargs):
        self.manifest.write_text(json.dumps(self.data))
        (self.root / "story.html").write_text(text, encoding="utf-8")
        return mentions.scan(self.manifest, **kwargs)

    def page(self, content):
        return self.run_scan(f"<html><body>{content}</body></html>")["pages"][0]

    def test_demo(self):
        result = mentions.scan(Path(__file__).resolve().parents[1] / "examples/mentions.json")
        self.assertEqual(result["counts"], dict(unlinked=1, linked=1, unknown=1, absent=0, own=0))

    @patch("scripts.mentions.verify_links.fetch")
    def test_queries_and_no_network_in_offline_mode(self, fetch):
        self.data.pop("pages")
        result = self.run_scan("", queries_only=True)
        self.assertEqual(len(result["queries"]), 3)
        self.assertIn('"Studio Kit" -site:studio-alt.example -site:studio.example', result["queries"])
        self.assertFalse(fetch.called)

    def test_text_matches_and_boundaries(self):
        result = self.page("We use <span>Studio</span> <em>KIT</em> today.")
        self.assertEqual(result["snippet"], "We use Studio KIT today.")
        self.assertEqual(result["match"], "Studio KIT")
        self.assertEqual(result["state"], "unlinked")
        self.assertEqual(self.page("A StudioKitten")["state"], "absent")
        self.assertEqual(self.page("스튜디오 키트 안내")["state"], "unlinked")

    def test_hidden_and_non_body_content(self):
        html = """<head><title>Studio Kit</title></head><body>
            A review <span aria-hidden="true">StudioKit</span>
            <div style="display: none !important">Studio Kit</div>
            <div hidden><b>Studio Kit</b></div><script>Studio Kit</script></body>"""
        self.assertEqual(self.run_scan(html)["pages"][0]["state"], "absent")

    def test_host_scope_and_relative_links(self):
        doc = '<base href="https://docs.studio-alt.example/"><a href="start">StudioKit</a>'
        self.assertEqual(self.page(doc)["links"], ["https://docs.studio-alt.example/start"])
        for target in ("www.studio.example", "sub.studio.example", "studio.example"):
            row = self.page(f'Studio Kit <a href="//{target}" rel="nofollow">Docs</a>')
            self.assertEqual(row["state"], "linked")
        for target in ("studio.example.evil.com", "notstudio.example"):
            self.assertEqual(self.page(f'<a href="//{target}">Studio Kit</a>')["state"], "unlinked")

    def test_unreliable_sources(self):
        for markup in ("<body>Studio Kit", "<body><script>StudioKit</script></body>",
                       "<title>Access denied</title><body>Studio Kit</body>",
                       '<body><meta http-equiv="refresh">Studio Kit</body>'):
            self.assertEqual(self.run_scan(markup)["pages"][0]["state"], "unknown")
        self.data["pages"][0]["status"] = 403
        self.assertEqual(self.page("Studio Kit")["state"], "unknown")

    @patch("scripts.mentions.verify_links.fetch")
    def test_validation_and_own_host(self, fetch):
        self.data["pages"][0]["url"] = "https://news.studio.example/test"
        out = self.root / "live"
        self.assertEqual(self.run_scan("", output=out)["pages"][0]["state"], "own")
        self.data["pages"].append({"url": "file:///private/host"})
        with self.assertRaises(ValueError):
            self.run_scan("", output=self.root / "second")
        self.assertFalse(fetch.called)

    @patch("scripts.mentions.verify_links.fetch")
    def test_live_replay_and_redirect(self, fetch):
        def reply(url, site, info):
            info.update(status=200, final_url="https://publisher.example/post")
            return "<body>Studio Kit</body>"
        fetch.side_effect = reply
        out = self.root / "batch"
        live = self.run_scan("<body>Different</body>", output=out)
        replay = mentions.scan(out / "replay.json")
        self.assertEqual(live["counts"], replay["counts"])
        self.assertEqual(live["counts"]["unlinked"], 1)
        self.assertEqual(replay["pages"][0]["final_url"], "https://publisher.example/post")
        with self.assertRaises(FileExistsError):
            self.run_scan("", output=out)
        fetch.assert_called_once()

    def test_invalid_input_and_snapshot_escape(self):
        self.data["pages"][0]["html"] = "../outside.html"
        with self.assertRaises(ValueError):
            self.page("StudioKit")
        self.data["aliases"] = "Kit"
        with self.assertRaises(ValueError):
            self.run_scan("", queries_only=True)
