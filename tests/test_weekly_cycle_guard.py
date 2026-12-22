
import unittest
from datetime import datetime,timedelta,timezone
from scripts import weekly_cycle_guard as g
UTC=timezone.utc
def dt(s): return datetime.fromisoformat(s).replace(tzinfo=UTC)
def row(id,week,when,final=True,season=2026,kind="REG",**kw):
    return {"game_id":id,"season":season,"week":week,"game_type":kind,"home_team":"KC","away_team":"NE","kickoff_utc":when,
            "home_score":20 if final else None,"away_score":23 if final else None,**kw}
def slate():
    return [row("2026_15_NE_KC",15,"2026-12-22T01:15:00Z"),row("2026_15_ATL_WAS",15,"2026-12-20T18:00:00Z"),
            row("2026_16_TEN_LV",16,"2026-12-24T20:15:00Z",False)]
def proof(now):
    return {"week_tested":"2026_week_15","generated_at_utc":now.isoformat(),
            "matched_player_game_markets":1,"completed_games_tested":1,"paired_challenger_comparisons":[{"matched_observations":1,"production_mae":1,"challenger_mae":1}],
            "frozen_forecasts_only":True,"post_kickoff_forecasts_excluded":True,
            "verified_player_results_source":"data/player-results.json","verified_game_results_source":"data/game-official-results.json",
            "forecast_archive_source":"data/weekly-shadow-forecasts.json"}
def receipt(target,now):
    return {"schema_version":1,"season":target["season"],"week":target["week"],"last_kickoff_utc":target["last_kickoff_utc"],
            "workflow_run_id":"123","started_at_utc":(now-timedelta(minutes=10)).isoformat(),
            "player_results_generated_at_utc":(now-timedelta(minutes=5)).isoformat(),"completed_at_utc":now.isoformat(),
            "matched_player_markets":1,"captured_games":["2026_15_NE_KC"],"graded_games":["2026_15_NE_KC"]}
class CycleGuardTests(unittest.TestCase):
    def test_delayed_tuesday_and_backstop(self):
        for when in ("2026-12-22T18:00:00","2026-12-23T20:00:00","2026-12-24T13:00:00"):
            now=dt(when); target=g.target_week(slate(),now)
            self.assertEqual(target["week"],15)
            self.assertTrue(g.plan("evaluation","schedule",target,now,{},{}))
        self.assertFalse(g.window(dt("2026-12-24T19:00:00"),"schedule"))
        self.assertTrue(g.window(dt("2026-12-22T18:00:00"),"push"))
        self.assertFalse(g.window(dt("2026-12-25T18:00:00"),"push"))
        self.assertIsNone(g.target_week(slate(),dt("2026-12-24T17:00:00")))
    def test_manual_and_stale_proof(self):
        now=dt("2026-12-24T16:00:00");target=g.target_week(slate(),now)
        self.assertTrue(g.plan("evaluation","workflow_dispatch",target,now,{},{}))
        p=proof(now);p["week_tested"]="2026_week_14"
        self.assertTrue(g.plan("evaluation","schedule",target,now,p,{}))
        self.assertFalse(g.plan("evaluation","schedule",target,now,proof(now),{}))
        p=proof(now);p["post_kickoff_forecasts_excluded"]=False
        self.assertTrue(g.plan("evaluation","schedule",target,now,p,{}))
    def test_actual_evaluation_receipt_and_no_duplicate(self):
        now=dt("2026-12-22T18:00:00");target=g.target_week(slate(),now)
        r=receipt(target,now)
        self.assertFalse(g.plan("evaluation","schedule",target,now,{},r))
        self.assertFalse(g.plan("weekly","workflow_run",target,now,{},r,"999"))
        self.assertTrue(g.plan("weekly","workflow_run",target,now,{},r,"123"))
        self.assertTrue(g.plan("weekly","schedule",target,now,{},r))
        self.assertFalse(g.plan("weekly","schedule",target,now,proof(now),r))
        self.assertFalse(g.plan("weekly","schedule",target,now,{},{}))
    def test_incomplete_or_offseason_no_backfill(self):
        now=dt("2026-12-22T18:00:00");rows=slate();rows[0]["home_score"]=None
        self.assertIsNone(g.target_week(rows,now))
        self.assertIsNone(g.target_week(slate(),dt("2027-03-02T18:00:00")))
        self.assertIsNone(g.target_week(slate(),dt("2026-12-24T20:16:00")))
    def test_season_rollover_january(self):
        now=dt("2027-01-12T18:00:00")
        s=[row("2026_18_NE_KC",18,"2027-01-10T18:00:00Z"),
           row("2026_19_ATL_WAS",19,"2027-01-16T20:00:00Z",False,kind="WC")]
        self.assertEqual(g.target_week(s,now)["week"],18)
        self.assertIsNone(g.target_week(s,dt("2027-01-19T18:00:00")))
    def test_nonzero_pregame_pair_and_fresh_artifacts(self):
        now=dt("2026-12-22T18:00:00");target=g.target_week(slate(),now);start=now-timedelta(minutes=15)
        hist={"players":[{"game_id":"2026_15_NE_KC","player_id":"p1","stat_key":"rushing_yards",
                         "projection":50,"kickoff_utc":"2026-12-22T01:15:00Z","captured_at":"2026-12-22T00:30:00Z"},
                        {"game_id":"2026_15_ATL_WAS","player_id":"p2","stat_key":"passing_yards",
                         "projection":200,"kickoff_utc":"2026-12-20T18:00:00Z","captured_at":"2026-12-20T17:00:00Z"}]}
        r={"generated_at_utc":(start+timedelta(minutes=1)).isoformat(),
           "rows":[{"game_id":"2026_15_NE_KC","player_id":"p1","stat_key":"rushing_yards","projection":50,"actual":44}]}
        c={"generated_at_utc":r["generated_at_utc"],"markets":[{}]}
        w={"updated_at_utc":now.isoformat(),"weights":{"rushing_yards":{}}}
        done=g.evaluation_receipt(target,start,now,"123","schedule",r,c,w,hist)
        self.assertEqual(done["matched_player_markets"],1)
        self.assertEqual(done["missing_captured_games"],["2026_15_ATL_WAS"])
        self.assertTrue(g.evaluation_valid(done,target,now))
        with self.assertRaises(ValueError):g.evaluation_receipt(target,now,now,"123","schedule",r,c,w,hist)
        hist["players"][0]["captured_at"]="2026-12-22T01:30:00Z"
        with self.assertRaises(ValueError):g.evaluation_receipt(target,start,now,"123","schedule",r,c,w,hist)
    def test_downstream_forecast_requires_exact_run_and_proof(self):
        now=dt("2026-12-22T18:00:00");target=g.target_week(slate(),now);p=proof(now)
        r=g.cycle_receipt(target,now-timedelta(minutes=1),now,"456",receipt(target,now),p,"sha")
        self.assertTrue(g.forecast_valid(r,p,"sha","456",now))
        self.assertFalse(g.forecast_valid(r,p,"sha","999",now))
        self.assertFalse(g.forecast_valid(r,p,"other","456",now))
        self.assertFalse(g.forecast_valid(r,p,"sha","456",dt("2026-12-24T21:00:00")))
        # A delayed downstream runner must not start a full forecast too close to kickoff.
        self.assertFalse(g.forecast_valid(r,p,"sha","456",dt("2026-12-24T19:00:00")))
        p["week_tested"]="2026_week_14"
        self.assertFalse(g.forecast_valid(r,p,"sha","456",now))
if __name__=="__main__":unittest.main()
