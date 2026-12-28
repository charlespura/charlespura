"""Focused checks for source provenance, partial history, and safe output updates."""

from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET


from scripts import update_profile_stats as stats


def snapshot():
    """Synthetic counts are confined to tests and never written to profile assets."""
    start = date(2026, 7, 9)
    return {
        "generated_at": "2026-10-28T02:39:36.073Z",
        "user": {"login": "charlespura", "repos": 88, "followers": 23, "following": 3},
        "range": {"from": "2025-10-26", "to": "2026-10-28"},
        "contributions": {"total": 2046},
        "streaks": {"current": {"days": 227}, "longest": {"days": 227}},
        "highlights": {"best_day": {"count": 50}},
        "heatmap": {"weeks": 16, "days": [
            {"date": str(start + timedelta(days=i)), "count": i % 6}
            for i in range(112)
        ]},
    }


class ProfileStatsTests(unittest.TestCase):
    def test_full_range_totals_and_streaks_are_not_recomputed_from_partial_history(self):
        data = snapshot()
        profile, source, days, stamp = stats.parse_snapshot(data)
        svg = stats.overview(profile, source, days, stamp)
        self.assertIn(">2,046</text>", svg)
        self.assertIn(">227 days</text>", svg)
        self.assertIn("26 Oct 2025", svg)
        self.assertIn("Source as of 2026-10-28 02:39 UTC", svg)
        self.assertEqual(len(days), 112)
        self.assertNotEqual(sum(day.count for day in days), data["contributions"]["total"])

    def test_public_and_private_repositories_are_shown_with_the_total(self):
        data = snapshot()
        data["user"].update(repos=106, public_repos=98, private_repos=8)
        svg = stats.overview(*stats.parse_snapshot(data))
        self.assertIn(">106</text>", svg)
        self.assertIn(">98 public · 8 private</text>", svg)
        self.assertIn("106 repositories (98 public · 8 private)", svg)

    def test_card_has_no_repository_split_without_private_repositories(self):
        for extra in ({}, {"public_repos": 88, "private_repos": 0}):
            data = snapshot()
            data["user"].update(extra)
            svg = stats.overview(*stats.parse_snapshot(data))
            self.assertIn(">88</text>", svg)
            self.assertNotIn("private", svg)

    def test_repository_split_must_add_up(self):
        for extra in ({"public_repos": 80, "private_repos": 7}, {"public_repos": 88}, {"public_repos": 90, "private_repos": -2}):
            data = snapshot()
            data["user"].update(extra)
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                stats.parse_snapshot(data)

    def test_graph_uses_exact_last_30_day_counts(self):
        _, _, days, stamp = stats.parse_snapshot(snapshot())
        svg = stats.recent_graph(days, stamp)
        total = sum(day.count for day in days[-30:])
        self.assertIn(f"{total} contributions ·", svg)
        self.assertIn(f"{days[-30].when}: {days[-30].count} contributions", svg)
        self.assertNotIn(f"{days[-31].when}: {days[-31].count} contributions", svg)

    def test_calendar_labels_available_history_instead_of_claiming_a_year(self):
        _, _, days, stamp = stats.parse_snapshot(snapshot())
        svg = stats.calendar_graph(days, stamp)
        self.assertIn("16 WEEKS", svg)
        self.assertIn("112 days", svg)
        self.assertNotIn("365", svg)

    def test_missing_duplicate_negative_and_future_daily_data_are_rejected(self):
        bad_cases = []
        data = snapshot()
        del data["heatmap"]["days"][30]
        bad_cases.append(data)
        data = snapshot()
        data["heatmap"]["days"][30]["date"] = data["heatmap"]["days"][29]["date"]
        bad_cases.append(data)
        data = snapshot()
        data["heatmap"]["days"][30]["count"] = -1
        bad_cases.append(data)
        data = snapshot()
        data["heatmap"]["days"][-1]["date"] = "2026-10-29"
        bad_cases.append(data)
        for data in bad_cases:
            with self.subTest(data=data), self.assertRaises(ValueError):
                stats.parse_snapshot(data)

    def test_bad_source_preserves_existing_assets(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("github-stats.svg", "contribution-graph.svg", "contribution-calendar.svg", "contribution-snake.svg"):
                (root / name).write_text("last good SVG", encoding="utf-8")
            data = snapshot()
            data["heatmap"]["days"] = []
            with self.assertRaises(ValueError):
                stats.generate(data, root)
            self.assertEqual([p.read_text() for p in root.glob("*.svg")], ["last good SVG"] * 4)

    def test_generated_svgs_parse_and_unchanged_snapshot_is_deterministic(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stats.generate(snapshot(), root)
            first = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*.svg")}
            self.assertEqual(len(first), 12)
            for content in first.values():
                svg = ET.fromstring(content)
                self.assertEqual(svg.attrib["role"], "img")
                self.assertTrue(svg.find("{http://www.w3.org/2000/svg}title").text)
                self.assertTrue(svg.find("{http://www.w3.org/2000/svg}desc").text)
            stats.generate(snapshot(), root)
            self.assertEqual(first, {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*.svg")})

    def test_failed_snake_render_preserves_all_graphics(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stats.generate(snapshot(), root)
            before = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*.svg")}
            with patch.object(stats, "render_snake", side_effect=ValueError("Cannot render the snake")):
                with self.assertRaises(ValueError):
                    stats.generate(snapshot(), root)
            self.assertEqual(before, {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*.svg")})

    def test_svg_text_is_escaped(self):
        fragment = stats.text(1, 2, '<unsafe> & "quoted"')
        parsed = ET.fromstring(fragment)
        self.assertEqual(parsed.text, '<unsafe> & "quoted"')


if __name__ == "__main__":
    unittest.main()
