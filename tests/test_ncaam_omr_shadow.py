from datetime import datetime, timezone, timedelta
from pathlib import Path
import importlib.util
import unittest

from college_basketball import project as m
from tools.ncaam_torvik_shadow import captures, preserve, summarize

# Supports isolated /tmp staging alongside the regular repo test suite.
try:
    from tools import ncaam_omr_shadow as omr
except ImportError:
    path = Path(__file__).parents[1] / "tools" / "ncaam_omr_shadow.py"
    spec = importlib.util.spec_from_file_location("omr", path)
    omr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(omr)


class OMRTest(unittest.TestCase):
    def setUp(self):
        self.tip = datetime(2026, 12, 22, 20, tzinfo=timezone.utc)
        self.now = self.tip - timedelta(minutes=30)
        self.past = [self.game(str(i), self.tip-timedelta(days=6-i), (70, 68))
                     for i in range(5)]
        self.late = self.game("late", self.tip-timedelta(hours=4), (70, 68))
        self.target = self.game("target", self.tip, None)
        self.advanced, self.raw = {}, {}
        for game in [*self.past, self.late]:
            for team, opp, ft, pts in [("1", "2", 12, 70), ("2", "1", 10, 68)]:
                self.raw[game.id, team] = dict(
                    opponent_team_id=opp, field_goals_attempted=60,
                    field_goals_made=25, three_point_field_goals_attempted=20,
                    three_point_field_goals_made=8, free_throws_attempted=16,
                    free_throws_made=ft, offensive_rebounds=10,
                    defensive_rebounds=25, team_score=pts, total_turnovers=10,
                )
                self.advanced[game.id, team] = (100,100,.48,.16,.28,.27,70)

    def game(self, id, when, score):
        return m.Game(id, 2027, when, "A", "B", False, score, "1", "2")

    def target_rows(self, games):
        return [x for g, x, _ in omr.packed(games, self.now, self.advanced, self.raw)
                if g.id == "target"]

    def test_profile_rejects_missing_wrong_and_impossible(self):
        r = self.raw["0", "1"]
        a = self.advanced["0", "1"]
        self.assertIsNotNone(omr.profile(r, a, "2", 70))
        self.assertIsNone(omr.profile(r, a, "2", 71))
        self.assertIsNone(omr.profile(r, a, "3", 70))
        self.assertIsNone(omr.profile({**r, "field_goals_attempted": ""}, a, "2", 70))
        self.assertIsNone(omr.profile({**r, "three_point_field_goals_made": 21}, a, "2", 70))

    def test_prior_guard_exact_width_and_minimum(self):
        clean = self.target_rows([*self.past, self.target])
        self.assertEqual(len(clean), 1)
        self.assertEqual(len(clean[0]), 99)
        self.assertEqual(clean, self.target_rows([*self.past, self.late, self.target]))
        self.assertEqual([], self.target_rows([*self.past[1:], self.late, self.target]))
        self.raw["0", "2"]["team_score"] = 999
        self.assertEqual([], self.target_rows([*self.past, self.target]))

    def test_naive_and_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            list(omr.packed([self.target], self.now.replace(tzinfo=None), {}, {}))
        with self.assertRaises(ValueError):
            list(omr.packed([self.target, self.target], self.now, {}, {}))

    def test_duplicate_team_box_rejected(self):
        rows = omr.raw_boxes("game_id,team_id,team_score\n1,2,75\n1,2,76\n1,3,80\n")
        self.assertNotIn(("1", "2"), rows)
        self.assertIn(("1", "3"), rows)

    def test_timed_schedule_rejects_naive_unknown_clock(self):
        text = ("id,start_date,time_valid,home_location,away_location,home_id,away_id,"
                "neutral_site,status_type_completed\n"
                "1,2026-12-22T20:00:00Z,true,A,B,1,2,false,false\n"
                "2,2026-12-22T20:00:00,true,A,B,1,2,false,false\n"
                "3,2026-12-22T20:00:00Z,false,A,B,1,2,false,false\n")
        self.assertEqual([g.id for g in omr.timed_schedule(text, 2027)], ["1"])

    def test_exact_lock_sidecar_and_late_rejection(self):
        quote = {"event_id": "X", "quoted": (self.tip-timedelta(minutes=35)).isoformat(),
                 "observed": (self.tip-timedelta(minutes=34)).isoformat(), "values": [-3.5]}
        lock = {"models": {"ml": [5,142]}, "captured": (self.tip-timedelta(minutes=32)).isoformat(),
                "quote": quote}
        official = {"target": {"kickoff": self.tip.isoformat(), "teams": ["1","2"],
                               "markets": {"spread": lock}}}
        saved = {}
        self.assertTrue(captures(official, saved, self.now))
        preserve(official, saved, {"target": (self.target,[2,138])}, self.now)
        self.assertEqual(saved["target|spread"]["quote"], quote)
        self.assertEqual(saved["target|spread"]["incumbent"], [5,142])
        self.assertFalse(captures(official, {}, self.tip-timedelta(minutes=9)))
        official["target"]["final"] = [70,68]
        self.assertEqual(summarize(official,saved)["spread"]["paired"], 1)
        self.assertEqual(summarize(official,saved)["spread"]["shadow_hits"], 1)
        self.assertEqual(summarize(official,saved)["spread"]["ml_hits"], 0)


if __name__ == "__main__":
    unittest.main()
