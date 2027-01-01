"""Synthetic Codex discovery and public endpoints, real free runner and saved reports."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import project, research

SITE = "studio.example"
ARTICLE = "https://article.example/post"
MENTION = "https://review.example/article"
DEAD = "https://studio.example/old"


def discover(domain):
    assert domain == SITE
    return dict(brand="Studio Kit", aliases=["스튜디오 키트"],
                sources=[ARTICLE, MENTION, ARTICLE, "https://restricted.example/auth?secret=never-store",
                         "https://blocked.example/post"],
                competitors=["alpha.example", "www.alpha.example", "offline.example"],
                resources=["https://alpha.example/pricing"])


def web(url, site, info):
    if "blocked" in url:
        info.update(status=403)
        return None
    info.update(status=200)
    link = f'<a href="{DEAD}">Go</a>' * 2 if url == ARTICLE else ""
    return f"<html><body>스튜디오 키트와는 달라요. Studio Kit’s guide {link}</body></html>"


def xml(url, host):
    if host == "offline.example":
        raise TimeoutError
    if url.endswith("robots.txt"):
        return b""
    path = "/about" if host == SITE else "/tools/contrast"
    return f"<urlset><url><loc>https://{host}{path}</loc></url></urlset>".encode()


class Journey(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ["socket.getaddrinfo", "socket.socket.connect", "subprocess.Popen",
                     "scripts.treg_import.load_calls", "scripts.plan.plan"]:
            blocker = patch(name, side_effect=AssertionError("unexpected external or provider call"))
            mock = blocker.start()
            self.addCleanup(blocker.stop)
            self.addCleanup(mock.assert_not_called)
        for name, fn in [("verify_links.fetch", web), ("sitemaps.fetch", xml),
                         ("reclaim.probe", lambda url, site: dict(url=url, status=404, state="broken"))]:
            obj = patch("scripts.research." + name, side_effect=fn)
            obj.start()
            self.addCleanup(obj.stop)

    def test_domain_only_with_partial_failure(self):
        for language in ("en", "ko"):
            folder = self.root / language
            data = research.run(SITE, discover(SITE), folder, language=language)
            self.assertEqual(project.read(folder / "research.json"), data)
            self.assertEqual(set(data["coverage"]), {"gsc", "sources", "destinations", "mentions", "sitemaps", "ideas"})
            self.assertEqual(data["coverage"]["gsc"]["status"], "skipped")
            self.assertEqual(data["coverage"]["sources"]["duplicates"], 1)
            self.assertEqual(data["coverage"]["sources"]["excluded"], 1)
            self.assertEqual(data["coverage"]["destinations"]["duplicates"], 1)
            self.assertEqual(data["coverage"]["sitemaps"]["duplicates"], 1)
            self.assertEqual(data["coverage"]["sitemaps"]["status"], "partial")
            self.assertEqual(data["opportunities"], [MENTION])
            self.assertEqual(data["audit"]["counts"]["unknown"], 1)
            md = (folder / "report.md").read_text()
            for text in ("HTTP 404", ARTICLE, MENTION, "/tools/contrast", "Search Console",
                         "확인 불가" if language == "ko" else "unknown"):
                self.assertIn(text, md)
            self.assertNotIn("never-store", str(data))
            research.verify_saved(folder)

    def test_missing_data_and_invalid_csv_are_explained(self):
        data = research.run(SITE, {}, self.root / "empty", [self.root / "absent.csv"])
        self.assertTrue(all(row.get("reason") for row in data["coverage"].values()
                            if row["status"] != "complete"))
        self.assertEqual(data["coverage"]["gsc"]["excluded"], 1)
        self.assertEqual(data["coverage"]["sources"]["status"], "skipped")

    def test_loss_and_same_count_substitution_fail(self):
        folder = self.root / "altered"
        data = research.run(SITE, discover(SITE), folder)
        path = folder / "report.md"
        md = path.read_text()
        path.write_text(md.replace(ARTICLE, MENTION))
        with self.assertRaises(ValueError):
            research.verify_saved(folder)
        path.write_text(md)
        for key in ("audit", "mentions", "recovery", "sitemaps", "ideas"):
            with self.subTest(key=key):
                changed = project.read(folder / "research.json")
                changed[key] = [] if isinstance(data[key], list) else None
                with self.assertRaises(ValueError):
                    research.validate(changed)
        data["audit"]["pages"][0]["url"] = MENTION
        with self.assertRaises(ValueError):
            research.validate(data)

    def test_cli_from_domain_with_simulated_agent_and_real_files(self):
        from contextlib import redirect_stdout
        import io
        import sys
        guide = Path(research.__file__).resolve().parents[1]
        self.assertIn("domain", (guide / "SKILL.md").read_text().lower())
        self.assertIn("scripts/research.py", (guide / "references/automatic.md").read_text())
        # Codex produces this file using only the domain as user input.
        manifest = self.root / "discovery.json"
        project.save(manifest, discover(SITE))
        folder = self.root / "cli"
        args = ["research.py", SITE, "--live", "--discovery", str(manifest), "--output", str(folder)]
        with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()) as out:
            research.main()
        self.assertEqual(Path(out.getvalue().strip()), folder / "report.md")
        self.assertEqual(research.verify_saved(folder)["site"], SITE)

    def test_caps_and_mismatch(self):
        items = discover(SITE)
        items["sources"] += [f"https://more.example/{i}" for i in range(24)]
        data = research.run(SITE, items, self.root / "capped")
        counts = data["coverage"]["sources"]
        self.assertEqual([counts[k] for k in ("collected", "duplicates", "excluded", "over_limit", "processed")],
                         [29, 1, 1, 7, 20])
        counts["over_limit"] -= 1
        with self.assertRaises(ValueError):
            research.validate(data)

    def test_release_requires_distinct_domains_languages_and_same_build(self):
        from scripts import verify_release
        folders = [self.root / lang for lang in ("en", "ko")]
        research.run(SITE, discover(SITE), folders[0])
        with self.assertRaises(ValueError):
            verify_release.verify([folders[0]] * 2)
        second = "other.example"
        def second_page(url, site, info):
            return web(url, site, info).replace(SITE, second) if url != "https://blocked.example/post" else None
        def second_map(url, host):
            if host == second:
                return xml(url, SITE).replace(SITE.encode(), second.encode())
            return xml(url, host)

        with patch.object(research.verify_links, "fetch", side_effect=second_page), \
                patch.object(research.sitemaps, "fetch", side_effect=second_map):
            research.run(second, discover(SITE), folders[1], language="ko")
        self.assertEqual(verify_release.verify(folders), research.fingerprint())
        with patch.object(research, "fingerprint", return_value="different"):
            with self.assertRaisesRegex(ValueError, "changed"):
                verify_release.verify(folders)

    def test_report_must_show_each_processed_url_and_the_six_stages(self):
        from scripts import research_checks, free_report
        folder = self.root / "evidence"
        data = research.run(SITE, discover(SITE), folder, language="ko")
        original = (folder / "report.md").read_text()
        for target in (ARTICLE, "## 브랜드 언급", "| 도착지 |", MENTION, "/tools/contrast"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                research_checks.check_markdown(data, original.replace(target, "omitted"), free_report.text)

    def test_reconcile_idea_truncation_and_gsc_skips(self):
        manifest = discover(SITE)
        manifest["resources"] += [f"https://alpha.example/tools/photo{i}" for i in range(15)]
        csv = self.root / "sources.csv"
        csv.write_text(f"Linking page\n{ARTICLE}\n")
        data = research.run(SITE, manifest, self.root / "combined", [csv, self.root / "missing.csv"])
        self.assertEqual(data["coverage"]["gsc"]["processed"], 1)
        self.assertEqual(data["coverage"]["gsc"]["excluded"], 1)
        self.assertGreater(len(data["ideas"]), 10)
        self.assertEqual(data["coverage"]["ideas"]["reported"], 10)
        self.assertEqual(data["coverage"]["ideas"]["processed"], len(data["ideas"]))
        self.assertEqual(data["coverage"]["sources"]["duplicates"], 2)

    def test_bilingual_domain_matrix_with_no_sitemaps_or_paid_provider(self):
        # Discovery is simulated. The user supplies only SITE. The agent supplies language and evidence.
        from scripts import research_checks, free_report
        labels = {
            "gsc": ("CSV files", "CSV 파일"), "sources": ("Source pages", "출처 페이지"),
            "destinations": ("Destinations", "도착지"), "mentions": ("Mention checks", "언급 검사"),
            "sitemaps": ("Competitor maps", "경쟁사 사이트맵"), "ideas": ("Idea candidates", "아이디어 후보"),
        }
        for language in ("en", "ko"):
            with self.subTest(language=language), patch.object(research.sitemaps, "fetch", side_effect=TimeoutError):
                folder = self.root / language
                data = research.run(SITE, discover(SITE), folder, language=language)
                self.assertEqual(set(data["coverage"]), set(labels))
                for stage in ("gsc", "sitemaps"):
                    self.assertEqual(data["coverage"][stage]["status"], "skipped")
                    self.assertEqual(data["coverage"][stage]["reason"], stage)
                for stage in ("sources", "mentions", "destinations"):
                    self.assertGreater(data["coverage"][stage]["processed"], 0)
                original = (folder / "report.md").read_text()
                for stage, names in labels.items():
                    prefix = "| " + names[language == "ko"] + " |"
                    row, = [line for line in original.splitlines() if line.startswith(prefix)]
                    wrong_status = row.rsplit("|", 2)[0] + "| incorrect |"
                    parts = row.split("|")
                    parts[2] = str(int(parts[2]) + 1)
                    for replacement in ("|".join(parts), "", row + "\n" + row, prefix + " 0 |", wrong_status):
                        with self.subTest(stage=stage, replacement=replacement), self.assertRaises(ValueError):
                            research_checks.check_markdown(data, original.replace(row, replacement), free_report.text)
                research.verify_saved(folder)

    def test_missing_legacy_coverage_is_not_a_complete_report(self):
        from scripts.research_checks import validate
        for data in ({}, {"coverage": None}, {"coverage": []}):
            with self.assertRaisesRegex(ValueError, "coverage"):
                validate(data)
