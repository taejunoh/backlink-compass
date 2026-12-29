"""Regression checks for the automatic Markdown report."""
import unittest

from scripts import research


def sample(language):
    source = "https://journal.example/post"
    target = "https://studio.example"
    links = [{"href": target + suffix} for suffix in ["", "/", "/#top", "/", "/", "/next"]]
    return dict(
        site="studio.example", checked_at="2026-12-29", language=language, gsc=None,
        audit=dict(pages=[dict(url=source, state="live", links=links),
                          dict(url=source + "2", state="missing", links=[])]),
        recovery=dict(destinations=[dict(url=target, state="reachable", status=200,
                                         confirmed_sources=[source], incoming_links=1)],
                      pair_checks=[dict(source_url=source, target_url=target,
                                        current_targets=[], state="changed")]),
        mentions=None, own=dict(url_count=3, partial=True),
        sitemaps=[dict(competitor=dict(host="other.example", url_count=5),
                       comparison="sample", competitor_only_paths=[])],
        ideas=[], notes=["studio.example · robots.txt unavailable",
                         "other.example · no usable sitemap", "CSV excluded · test.csv",
                         "sources excluded or over cap · 2", "destinations excluded or over cap · 3",
                         "competitor excluded · other.example", "alternate host · https://www.studio.example/"])


class RenderTests(unittest.TestCase):
    def test_korean_status_and_limits(self):
        report = research.render(sample("ko"))
        for word in ("live", "missing", "reachable", "changed", "sample", "partial",
                     "unavailable", "no usable", "excluded", "over cap", "alternate host"):
            self.assertNotIn(word, report)
        for word in ("링크 확인", "링크 없음", "변경", "부분 표본", "조회 실패", "한도", "다른 호스트"):
            self.assertIn(word, report)

    def test_merge_same_destination_before_truncation_in_both_languages(self):
        for language in ("en", "ko"):
            data = sample(language)
            report = research.render(data)
            self.assertEqual(report.count("  - → "), 2)
            self.assertIn("  - → https://studio.example/next", report)
            self.assertEqual(len(data["audit"]["pages"][0]["links"]), 6)
            if language == "en":
                self.assertIn("reachable · HTTP 200", report)
                self.assertIn("sources excluded or over cap · 2", report)

    def test_mark_path_hypotheses_after_reviewed_ideas(self):
        data = sample("ko")
        data["ideas"] = [dict(basis=basis, title=title, priority=i, input="색상", output="명암비",
                              value="비교", effort="중간", test="확인", source_url="https://other.example/")
                         for i, (basis, title) in enumerate([("page", "사례"), ("path", "추정")], 1)]
        report = research.render(data)
        self.assertIn("URL 표기", report.split("1. 사례")[1])

    def test_alternate_host_is_not_a_missing_citation(self):
        for language, state in (("en", "alternate host"), ("ko", "별칭 호스트 링크")):
            data = sample(language)
            row = data["audit"]["pages"][1]
            row["alternate_links"] = [{"href": "https://www.studio.example/old"}] * 2
            report = research.render(data)
            self.assertIn(f"- {state} · {row['url']}", report)
            self.assertEqual(report.count("  - → https://www.studio.example/old"), 1)

    def test_inconclusive_html_and_http_404_do_not_establish_deletion(self):
        data = sample("ko")
        data["audit"]["pages"] = [
            dict(url="https://source.example/", links=[], state="gone", status=404),
            dict(url="https://source.example/b", links=[], state="unknown", status=200,
                 reason="incomplete page, refresh or possible challenge")]
        report = research.render(data)
        self.assertNotIn("삭제", report)
        self.assertIn("HTTP 404", report)
        self.assertIn("HTML", report)

    def test_confirmed_pair_does_not_repeat_the_destination(self):
        data = sample("en")
        pair = data["recovery"]["pair_checks"][0]
        pair.update(state="confirmed", current_targets=[pair["target_url"] + "/"])
        line = next(x for x in research.render(data).splitlines() if "GSC confirmed" in x)
        self.assertEqual(line.count(pair["target_url"]), 1)
