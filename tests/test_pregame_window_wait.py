import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from scripts.check_pregame_forecast_window import MAX_MINUTES, MIN_MINUTES
from scripts.pregame_window_wait import (
    CAPTURE_OPEN_MINUTES,
    CAPTURE_TARGET_MINUTES,
    FORECAST_TARGET_MINUTES,
    capture_plan,
    follow_up_arms,
    forecast_plan,
    gate,
)

CENTRAL = ZoneInfo("America/Chicago")


def at(day, hour, minute):
    return datetime(2026, 11, day, hour, minute, tzinfo=CENTRAL)


def sunday_games():
    return [
        {"game_id": "noon", "kickoff_utc": at(29, 12, 0).isoformat()},
        {"game_id": "early", "kickoff_utc": at(29, 15, 5).isoformat()},
        {"game_id": "late", "kickoff_utc": at(29, 15, 25).isoformat()},
        {"game_id": "night", "kickoff_utc": at(29, 19, 20).isoformat()},
    ]


class PregameWindowWaitTests(unittest.TestCase):
    def test_targets_stay_inside_the_existing_windows(self):
        self.assertLessEqual(MIN_MINUTES, FORECAST_TARGET_MINUTES)
        self.assertLessEqual(FORECAST_TARGET_MINUTES, 120)
        self.assertLessEqual(FORECAST_TARGET_MINUTES, MAX_MINUTES)
        self.assertLess(30, CAPTURE_TARGET_MINUTES)
        self.assertLessEqual(CAPTURE_TARGET_MINUTES, CAPTURE_OPEN_MINUTES)

    def test_sunday_morning_tick_waits_for_the_noon_forecast(self):
        decision = forecast_plan(sunday_games(), None, at(29, 8, 22))
        self.assertEqual(decision.action, "sleep")
        self.assertAlmostEqual(decision.seconds, (at(29, 10, 5) - at(29, 8, 22)).total_seconds(), delta=1)

    def test_noon_target_runs_and_groups_the_afternoon_kickoffs(self):
        games = sunday_games()
        self.assertEqual(forecast_plan(games, None, at(29, 10, 5)).action, "run")
        built = at(29, 10, 10)
        waiting = forecast_plan(games, built, at(29, 13, 0))
        self.assertEqual(waiting.action, "sleep")
        self.assertAlmostEqual(waiting.seconds, 30 * 60, delta=1)
        self.assertEqual(forecast_plan(games, built, at(29, 13, 30)).action, "run")

    def test_capture_starts_inside_t45_to_t30(self):
        games = sunday_games()
        early = capture_plan(games, at(29, 11, 0))
        self.assertEqual(early.action, "sleep")
        self.assertAlmostEqual(early.seconds, 18 * 60, delta=1)
        self.assertEqual(capture_plan(games, at(29, 11, 20)).action, "run")
        self.assertEqual(capture_plan(games, at(29, 11, 18)).action, "run")
        # 3:05 is past T-30. Follow-up must not start another capture of that group.
        nxt = capture_plan(games, at(29, 14, 40), later_only=True)
        self.assertNotEqual(nxt.action, "run")
        self.assertTrue(follow_up_arms(nxt))

    def test_a_tick_hours_away_chains_and_a_far_tick_does_not(self):
        games = sunday_games()
        self.assertEqual(forecast_plan(games, None, at(29, 2, 0)).action, "chain")
        self.assertEqual(forecast_plan(games, None, at(28, 12, 0)).action, "skip")

    def test_manual_forecast_publishes_now_unless_it_asks_to_wait(self):
        now = at(28, 12, 0)
        self.assertEqual(gate("forecast", sunday_games(), None, now, event="workflow_dispatch").action, "run")
        self.assertEqual(
            gate("forecast", sunday_games(), None, now, event="workflow_dispatch", arm=True).action,
            "skip",
        )

    def test_t25_does_not_rerun_or_redispatch_that_group(self):
        kickoff = at(29, 12, 0)
        games = [{"kickoff_utc": kickoff.isoformat()}]
        now = kickoff - timedelta(minutes=25)
        decision = capture_plan(games, now)
        self.assertEqual(decision.action, "skip")
        self.assertFalse(follow_up_arms(decision))
        self.assertEqual(capture_plan(games, now, later_only=True).action, "skip")
        # The dispatched run used to see "within 45 minutes" and capture again.
        self.assertNotEqual(capture_plan(games, kickoff - timedelta(minutes=20)).action, "run")
        self.assertEqual(capture_plan(games, kickoff - timedelta(minutes=30)).action, "skip")

    def test_after_t30_follow_up_still_arms_snf_and_mnf(self):
        games = [
            {"kickoff_utc": at(29, 12, 0).isoformat()},
            {"kickoff_utc": at(29, 19, 20).isoformat()},
            {"kickoff_utc": at(30, 19, 15).isoformat()},
        ]
        now = at(29, 12, 0) - timedelta(minutes=25)
        decision = capture_plan(games, now, later_only=True)
        self.assertIn(decision.action, ("sleep", "chain"))
        self.assertNotEqual(capture_plan(games, now).action, "run")
        self.assertTrue(follow_up_arms(decision))
        # SNF is the next group, not Monday, and it is not an immediate capture.
        snf = at(29, 19, 20)
        self.assertGreater(decision.seconds, 0)
        self.assertLess(decision.seconds, (snf - now).total_seconds())

    def test_a_stale_build_does_not_count_as_covering_the_kickoff(self):
        kickoff = at(29, 12, 0)
        games = [{"kickoff_utc": kickoff.isoformat()}]
        stale = kickoff - timedelta(hours=3)
        self.assertEqual(forecast_plan(games, stale, kickoff - timedelta(minutes=115)).action, "run")


if __name__ == "__main__":
    unittest.main()
