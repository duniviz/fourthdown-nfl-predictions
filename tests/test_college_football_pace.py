"""College football pace input, timing, and fallback tests."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from college import pace
from college import project


NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)
GUARD = project.FINAL_GUARD
CSV_HEADER = "game_id,team_id,drive_id,start_period,offensive_plays\n"


def game(gid, when, scores=(24, 14), season=2026):
    return project.Game(gid, season, "1", "regular", when, "1", "2", "Army", "Navy", False, scores)


def drives(play_count=6):
    return {"1": [play_count] * 10, "2": [play_count] * 12}


class FootballPaceTests(unittest.TestCase):
    def test_archive_parsing_rejects_conflicts_and_wrong_team(self):
        raw = CSV_HEADER + """1,1,10,1,7
1,1,10,1,7
1,2,11,4,8
1,2,12,5,6
1,2,13,4,0
2,1,20,1,4
2,1,20,1,5
3,9,30,2,6
4,2,40,2,6
"""
        parsed = pace.parse_drives(raw, {str(n): {"1", "2"} for n in range(1, 4)})
        self.assertEqual(parsed, {"1": {"1": [7], "2": [8]}})
        with self.assertRaises(ValueError):
            pace.parse_drives("game_id,team_id\n1,1\n", {"1": {"1", "2"}})

    def test_exact_features_and_observation_bound(self):
        past = [game("1", NOW - timedelta(days=10)), game("2", NOW - timedelta(days=3))]
        not_observed = game("3", NOW - GUARD + timedelta(minutes=1))
        future = game("4", NOW + timedelta(days=3), None)
        rows = [*past, not_observed, future]
        data = {g.id: drives() for g in past} | {not_observed.id: drives(9)}
        vector = pace.pace_by_game(rows, data, NOW, GUARD)[future.id]
        self.assertEqual(len(vector), 12)
        self.assertEqual(vector[4], 2)
        self.assertEqual(vector[9], 2)
        self.assertAlmostEqual(vector[0], (3 * 12 + 1.9 * 10) / 4.9)
        self.assertAlmostEqual(vector[2], (3 * 67 + 1.9 * 60) / 4.9)
        self.assertIsNone(pace.ineligible_reason(future, rows, data, {future.id: vector}, NOW, GUARD))

    def test_season_reset_and_missing_prior_game_fallback(self):
        base = [game("1", NOW - timedelta(days=10), season=2025), game("2", NOW - timedelta(days=3))]
        future = game("3", NOW + timedelta(days=3), None)
        data = {"1": drives(), "2": drives()}
        self.assertNotIn(future.id, pace.pace_by_game([*base, future], data, NOW, GUARD))
        self.assertEqual(pace.ineligible_reason(future, base, data, {}, NOW, GUARD), "pace_cold_start")
        extra = game("4", NOW - timedelta(days=1))
        self.assertEqual(pace.ineligible_reason(future, [*base, extra], data, {}, NOW, GUARD),
                         "pace_history_unverified")

    def test_publish_preserves_regular_and_missing_feed_uses_exact_baseline(self):
        past = [game("1", NOW - timedelta(days=10)), game("2", NOW - timedelta(days=3))]
        future = game("3", NOW + timedelta(days=3), None)
        rows = [(g, [0] * 26, (1.5, 50)) for g in [*past, future]]
        sources = set(range(pace.PACE_START, 2027))
        with (patch.object(project, "features", return_value=rows),
              patch.object(project, "train", side_effect=lambda rs: len(rs[0][1])),
              patch.object(project, "predict", side_effect=lambda n, rs: [(3 if n == 26 else 7, 48)] * len(rs))):
            def publish(data):
                return project.publish([*past, future], NOW, 2026, {}, [], "not_requested",
                                       allow_lock=False, drive_data=data)["upcoming"][0]
            baseline = publish(None)
            missing = publish(({}, sources - {2026}))
            incomplete = publish(({"1": drives()}, sources))
            live = publish(({"1": drives(), "2": drives()}, sources))
        for r in (missing, incomplete, live):
            self.assertEqual(r["regular"], baseline["regular"])
            self.assertEqual(r["lines"], baseline["lines"])
        self.assertEqual(missing["ml"], baseline["ml"])
        self.assertEqual(incomplete["ml"], baseline["ml"])
        self.assertEqual(missing["ml_pace_fallback"], "pace_current_feed_missing")
        self.assertEqual(incomplete["ml_pace_fallback"], "pace_history_unverified")
        self.assertEqual(live["ml_variant"], "pace_v1")
        self.assertNotEqual(live["ml"], baseline["ml"])


if __name__ == "__main__":
    unittest.main()
