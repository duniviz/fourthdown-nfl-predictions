import unittest
from datetime import timedelta
from tools.pipeline_reconciliation import capture_check, grade_check, scoreboard_games, stamp

T = "2026-12-04T01:15:00Z"
GAME = "2026_13_KC_LA"
FORECAST = "2026-12-03T23:05:00Z"
BATCH_AT = "2026-12-03T23:20:00Z"
PUBLISHED = "2026-12-03T23:22:00Z"
SAVE = "2026-12-04T00:45:00Z"
QUOTE = "2026-12-04T00:40:00Z"


class PipelineReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.kick = stamp(T)
        self.game = {"game_id": GAME, "kickoff_utc": T}
        self.team_batch = {
            "game_id": GAME, "player_id": "GAME", "market": "game_total", "kickoff_utc": T,
            "source_forecast_at_utc": FORECAST, "generated_at_utc": BATCH_AT,
            "published_at_utc": PUBLISHED, "predictions": {"current": 45},
        }
        self.lock = {
            **self.game, "home": "LA", "away": "KC", "lock_status": "official",
            "captured_at_utc": SAVE, "forecast_at_utc": FORECAST, "dk_at_utc": QUOTE,
            "dk_total": 43.5, "dk_home_spread": -1.5, "projected_total": 42,
            "projected_margin_home": 2,
            "game_ml_shadow": {"markets":{"game_total":{"candidate":45}}},
            "game_ml_card_evidence": {"game_total": self.team_batch},
        }
        self.count_batch = {
            **self.team_batch, "player_id": "p", "market": "player_receptions",
            "count_source_sha256": "d"*64, "source_commit":"a"*40,
            "selected":{"model":"ridge","samples":12}, "predictions":{"ridge":3.2},
        }
        self.snap = {
            "game_id": GAME, "kickoff": T, "player_id": "p", "player": "Player",
            "market": "player_receptions", "projection": 4,
            "captured_at": "2026-12-03T23:24:00Z", "saved_at_utc": SAVE,
            "dk_captured_at": QUOTE, "dk_line":3.5, "count_source_sha256":"d"*64,
            "count_ml_card_evidence":self.count_batch,
        }

    def check_capture(self, lock=None, snap=None, early=20, batches=None):
        return capture_check([self.game],[lock if lock is not None else self.lock],
                             [snap if snap is not None else self.snap],
                             batches if batches is not None else [self.team_batch,self.count_batch],
                             self.kick-timedelta(minutes=early))

    def test_detects_dropped_team_and_count_ml_before_kickoff(self):
        errors, warnings, summary = self.check_capture(
            {**self.lock,"game_ml_card_evidence":{}},{**self.snap,"count_ml_card_evidence":None})
        self.assertEqual(len(errors),2)
        self.assertTrue(any("game_total" in x for x in errors))
        self.assertTrue(any("player_receptions" in x for x in errors))

    def test_healthy_and_unavailable_lines_are_distinct(self):
        errors,warnings,summary=self.check_capture()
        self.assertFalse(errors)
        self.assertIn("1/1",summary[0])
        errors,warnings,summary=self.check_capture({**self.lock,"dk_total":None},
                                                   {**self.snap,"dk_line":None})
        self.assertFalse(errors)
        self.assertTrue(any("line unavailable" in x for x in warnings))
        self.assertTrue(any("no verified player" in x for x in warnings))
        self.assertEqual(self.check_capture(early=32),([],[],[]))

    def test_picks_generated_after_lock_are_not_expected(self):
        late={**self.count_batch, "generated_at_utc":"2026-12-04T00:46:00Z",
              "published_at_utc":"2026-12-04T00:47:00Z"}
        errors,_,_=self.check_capture(snap={**self.snap,"count_ml_card_evidence":None},
                                      batches=[self.team_batch,late])
        self.assertFalse(errors)

    def test_eligible_grades_missing_or_wrong_fail_but_missing_lines_do_not(self):
        final={**self.game, "home_score":10, "away_score":17}
        player={"game_id":GAME,"player_id":"p","stat_key":"receptions","projection":4,"actual":5}
        team_detail={"label":"KC @ LA","game_id":GAME,"dk_line":43.5,
                     "regular_pick_result":"hit","ml_pick_result":"miss"}
        prop_detail={**team_detail,"label":"Player","dk_line":3.5}
        def report(team,prop):
            return {"weeks":[{"markets":[{"market":"game_total","details":team},
                                         {"market":"receptions","details":prop}]}]}
        now=self.kick+timedelta(hours=10)
        args=([self.lock],[self.snap],[final],[player])
        self.assertFalse(grade_check(*args,report([team_detail],[prop_detail]),[],now)[0])
        errors=grade_check(*args,report([], [{**prop_detail,"ml_pick_result":"hit"}]),[],now)[0]
        self.assertEqual(len(errors),2)
        self.assertFalse(grade_check([self.lock],[{**self.snap,"dk_line":None}],[final],[player],
                                     report([team_detail],[]),[],now)[0])

    def test_final_from_backup_detects_missing_grader_only_after_grace(self):
        event={"date":T,"season":{"year":2026},"week":{"number":13},
               "competitions":[{"competitors":[{"homeAway":"home","team":{"abbreviation":"LAR"}},
                             {"homeAway":"away","team":{"abbreviation":"KC"}}],
                             "status":{"type":{"name":"STATUS_FINAL","state":"post","completed":True}}}]}
        scoreboard=list(scoreboard_games([event]))
        self.assertEqual(scoreboard[0]["game_id"],GAME)
        self.assertFalse(grade_check([],[],[],[],{},[],self.kick+timedelta(hours=7),scoreboard)[0])
        self.assertEqual(len(grade_check([],[],[],[],{},[],self.kick+timedelta(hours=9),scoreboard)[0]),1)


if __name__ == "__main__":
    unittest.main()
