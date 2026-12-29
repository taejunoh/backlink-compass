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

    def test_korean_particles_preserve_the_brand_and_do_not_match_prefixes(self):
        for name, suffix in (("스튜디오 키트", "를"), ("Studio Kit", "은"), ("StudioKit", "에서는"),
                             ("스튜디오 키트", "와"), ("Studio Kit", "으로도")):
            with self.subTest(name=name, suffix=suffix):
                row = self.page(f"{name}{suffix} 추천합니다.")
                self.assertEqual(row["state"], "unlinked")
                self.assertEqual(row["match"], name)
        self.assertEqual(self.page('<a href="https://studio.example/">스튜디오 키트</a>를 추천합니다.')["state"],
                         "linked")
        for text in ("스튜디오 키트박스", "스튜디오 키트에서부터가족", "큰스튜디오 키트", "Studio Kit이름"):
            self.assertEqual(self.page(text)["state"], "absent", text)

    def test_compound_particles_on_korean_and_english_names(self):
        for name, suffix in (("스튜디오 키트", "와는"), ("Studio Kit", "과도"),
                             ("Studio-Kit", "보다는"), ("스튜디오 키트", "만으로도"),
                             ("StudioKit", "에서부터는"), ("Studio Kits", "와도")):
            with self.subTest(name=name, suffix=suffix):
                row = self.page(f"{name}{suffix} 비교해 보세요.")
                self.assertEqual(row["state"], "unlinked")
                self.assertEqual(row["match"], name)
        self.assertEqual(self.page('<a href="/go">Studio-Kit’s</a> guide')["state"], "unlinked")
        self.assertEqual(self.page('<a href="https://studio.example">스튜디오 키트</a>와는 달라요.')["state"],
                         "linked")
        for text in ("스튜디오 키트와는별개", "StudioKit과도기", "Studio Kits와도2",
                     "Studio-Kitten", "Studio-KitsPlus", "Studio Kit와는X"):
            self.assertEqual(self.page(text)["state"], "absent", text)

    def test_english_hyphens_possessives_and_regular_plurals(self):
        for text in ("Studio-Kit’s plans", "Studio Kit's pricing", "Studio‑Kits", "Studio Kits’ reviews",
                     "STUDIO KITS", "StudioKit's documentation"):
            self.assertEqual(self.page(text)["state"], "unlinked", text)
        for text in ("PreStudio-Kit", "Studio Kitsch", "Studio-Kittens", "StudioKits2", "Studio Kitten"):
            self.assertEqual(self.page(text)["state"], "absent", text)
        self.data["brand"] = "Tool-Box"
        self.data["aliases"] = ["Test Library", "C++"]
        for text in ("Tool Boxes", "Test Libraries", "C++"):
            self.assertEqual(self.page(text)["state"], "unlinked", text)
        self.assertEqual(self.page("C programming")["state"], "absent")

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
