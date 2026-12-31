import unittest
from datetime import datetime, timedelta, timezone
from scripts.pregame_data_health import inspect, blocking_issues
from live.parlay_budget import HOLD_UNTIL

NOW=datetime(2026,12,22,17,0,tzinfo=timezone.utc)
KICK=NOW+timedelta(hours=1)
def iso(d): return d.isoformat()

def fixture(now=NOW):
    kick=now+timedelta(hours=1)
    game={"game_id":"g","home":"LA","away":"WAS","kickoff_utc":iso(kick),"projected_home_score":22,"projected_away_score":20,"projected_total":42,"projected_margin_home":2}
    stamp=iso(now-timedelta(minutes=5))
    q={"game_id":"provider","home":"LA","away":"WAS","bookmaker":"draftkings","provider_timestamp_status":"valid","commence_time":iso(kick),"observed_at_utc":stamp,"home_spread":-2,"total":44,"home_moneyline_price":-130,"away_moneyline_price":115}
    for field in ("home_spread","total","home_moneyline_price","away_moneyline_price"):
        q[field+"_last_verified_at_utc"]=stamp
        q[field+"_observed_at_utc"]=stamp
    candidates=[{"game_id":"g","market":mk,"player_id":"GAME","kickoff_utc":iso(kick),"source_forecast_at_utc":stamp,"generated_at_utc":stamp,"selected":{"model":"ridge"},"predictions":{"ridge":value}} for mk,value in [("game_margin_home",2),("game_total",42)]]
    schedule={"updated_at_utc":stamp,"events":[{"id":"espn","date":iso(kick),"status":{"type":{"state":"pre"}},"competitions":[{"competitors":[{"homeAway":"home","team":{"abbreviation":"LAR"}},{"homeAway":"away","team":{"abbreviation":"WSH"}}]}]}]}
    projection={"home_margin":2,"total":42,"home_points":22,"away_points":20}
    college={"generated_at":stamp,"odds_coverage":{"status":"checked","unmatched_events":0},"upcoming":[{"id":"c","home":"Home","away":"Away","kickoff":iso(kick),"regular":projection,"ml":dict(projection),"lines":{}}]}
    return {"nfl":{"season":2026,"week":16,"generated_at_utc":stamp,"games":[game]},"nfl_dk":{"snapshot_date_utc":stamp,"games":[q]},"nfl_schedule":schedule,"nfl_ml":{"candidates":candidates},"fbs":college,"ncaam":college,
      "nfl_players":{"season":2026,"week":16,"generated_at_utc":stamp,"players":[{"game_id":"g","projection":40}]},
      "nfl_counts":{"season":2026,"week":16,"generated_at_utc":stamp,"players":[{"game_id":"g","projection":4}]},
      "nfl_prop_desk":{"season":2026,"week":16,"generated_at_utc":stamp},
      "nfl_prop_dk":{"bookmaker":"draftkings","generated_at_utc":stamp}}


class DataHealthTest(unittest.TestCase):
    def kinds(self, sport, data):
        return [i["kind"] for i in inspect(data,NOW)[sport]["issues"]]

    def test_current_forecast_and_aliases(self):
        r=inspect(fixture(),NOW)
        self.assertFalse(r["NFL"]["issues"])
        self.assertEqual(r["NFL"]["counts"]["verified_markets"],3)
        self.assertEqual(r["NCAAM"]["counts"]["no_quote"],1)
        self.assertFalse(r["NCAAM"]["issues"])

    def test_missing_forecast_detected_by_independent_schedule(self):
        x=fixture();x["nfl"]["games"]=[]
        self.assertIn("missing_projection",self.kinds("NFL",x))
        self.assertIn("unmatched_odds",self.kinds("NFL",x))

    def test_stale_odds_and_invalid_quote_are_distinct(self):
        x=fixture();q=x["nfl_dk"]["games"][0]
        for f in ("home_spread","total","home_moneyline_price","away_moneyline_price"):
            q[f+"_observed_at_utc"]=q[f+"_last_verified_at_utc"]=iso(NOW-timedelta(hours=3))
        self.assertIn("stale_odds",self.kinds("NFL",x))
        q["total_last_verified_at_utc"]=iso(NOW+timedelta(minutes=1))
        self.assertIn("unverified_market",self.kinds("NFL",x))
        self.assertEqual(inspect(x,NOW)["NFL"]["counts"]["verified_markets"],2)

    def test_missing_ml_does_not_fallback(self):
        x=fixture();x["nfl_ml"]["candidates"][0]["source_forecast_at_utc"]=iso(NOW-timedelta(days=1))
        self.assertIn("missing_ml",self.kinds("NFL",x))

    def test_valid_published_fallback_is_not_missing_ml(self):
        x=fixture();x["nfl_ml"]["candidates"]=[]
        x["nfl"]["games"][0]["game_ml_shadow"]={"markets":{m:{"candidate":n,"trained_season":2026,"trained_week":15}
             for m,n in (("game_margin_home",4),("game_total",40))}}
        r=inspect(x,NOW)["NFL"]
        self.assertNotIn("missing_ml",[i["kind"] for i in r["issues"]])
        self.assertEqual(r["counts"]["ml_fallback_markets"],2)
        x["nfl"]["games"][0]["game_ml_shadow"]["markets"]["game_total"]["trained_week"]=12
        self.assertIn("missing_ml",self.kinds("NFL",x))

    def test_quote_requires_exact_kickoff(self):
        x=fixture();x["nfl_dk"]["games"][0]["commence_time"]=iso(KICK+timedelta(minutes=2))
        self.assertIn("unmatched_odds",self.kinds("NFL",x))
        self.assertEqual(inspect(x,NOW)["NFL"]["counts"]["verified_markets"],0)

    def test_stale_prop_desk_does_not_hide_current_primary(self):
        x=fixture();x["nfl_prop_desk"]["week"]=15
        r=inspect(x,NOW)["NFL"]
        self.assertTrue(any(i["kind"]=="stale_player_feed" and i["game"]=="NFL research prop desk" for i in r["issues"]))
        self.assertEqual(r["counts"]["nfl_players_games"],1)

    def test_college_legitimate_non_odds_refresh_is_not_stale_feed(self):
        x=fixture();x["fbs"]["odds_coverage"]={"status":"not_requested"}
        self.assertIn("unchecked_odds",self.kinds("NCAAF",x))
        self.assertNotIn("stale_feed",self.kinds("NCAAF",x))

    def test_college_display_only_is_not_verified(self):
        x=fixture();g=x["fbs"]["upcoming"][0]
        g["display_lines"]={"source":"DraftKings via ESPN","display_only":True,"total":55}
        r=inspect(x,NOW)["NCAAF"]
        self.assertEqual(r["counts"]["display_only"],1)
        self.assertEqual(r["counts"]["verified_markets"],0)
        self.assertFalse(r["issues"])

    def test_duplicate_dk_event_non_verified(self):
        x=fixture();q=x["nfl_dk"]["games"][0]
        x["nfl_dk"]["games"].append(dict(q))
        self.assertIn("ambiguous_odds",self.kinds("NFL",x))
        self.assertEqual(inspect(x,NOW)["NFL"]["counts"]["verified_markets"],0)

    def test_cutoff_and_future_timestamp(self):
        x=fixture();x["nfl"]["generated_at_utc"]=iso(NOW+timedelta(minutes=5))
        self.assertIn("missing_projection",self.kinds("NFL",x))
        self.assertIn("stale_feed",self.kinds("NFL",x))
        self.assertEqual(inspect(x,KICK)["NFL"]["counts"]["upcoming"],0)

    def test_malformed_and_missing_feeds(self):
        self.assertIn("invalid_feed",self.kinds("NFL",{}))
        self.assertIn("invalid_feed",self.kinds("NCAAF",{}))

    def test_expired_parlay_snapshot_during_hold_and_at_reset(self):
        for now in (HOLD_UNTIL-timedelta(seconds=1), HOLD_UNTIL):
            x=fixture(now)
            x["nfl_dk"].update(source="ParlayAPI",snapshot_date_utc=iso(now-timedelta(days=3)),games=[])
            x["nfl_prop_dk"].update(source="ParlayAPI",generated_at_utc=iso(now-timedelta(days=3)))
            x["fbs"]["odds_coverage"]["status"]="budget_skipped"
            r=inspect(x,now)
            self.assertEqual(r["NFL"]["counts"]["verified_markets"],0)
            self.assertIn("no_quote",[i["kind"] for i in r["NFL"]["issues"]])
            self.assertEqual(blocking_issues(r),now>=HOLD_UNTIL)
            self.assertEqual(any(i["kind"]=="odds_budget_hold" for i in r["NFL"]["issues"]),now<HOLD_UNTIL)
            self.assertEqual(any(i["kind"]=="odds_budget_hold" for i in r["NCAAM"]["issues"]),now<HOLD_UNTIL)

    def test_hold_does_not_hide_corrupt_or_other_stale_feeds(self):
        now=HOLD_UNTIL-timedelta(hours=1)
        for bad in (None,"invalid",iso(now+timedelta(minutes=1))):
            x=fixture(now)
            x["nfl_dk"].update(source="ParlayAPI",snapshot_date_utc=bad)
            self.assertTrue(blocking_issues(inspect(x,now)))
        x=fixture(now)
        x["nfl_dk"].update(source="SportsGameOdds",snapshot_date_utc=iso(now-timedelta(days=3)))
        self.assertTrue(blocking_issues(inspect(x,now)))
        x=fixture(now)
        x["nfl_dk"].update(source="ParlayAPI",snapshot_date_utc=iso(now-timedelta(days=3)),games=None)
        self.assertTrue(blocking_issues(inspect(x,now)))
        x=fixture(now)
        x["nfl_dk"].update(source="ParlayAPI",snapshot_date_utc=iso(now-timedelta(days=3)))
        x["nfl"]["generated_at_utc"]=iso(now-timedelta(days=3))
        self.assertTrue(blocking_issues(inspect(x,now)))

    def test_college_partial_market_not_a_loss(self):
        x=fixture();g=x["fbs"]["upcoming"][0];stamp=iso(NOW)
        g["lines"]={"source":"DraftKings via ParlayAPI","event_id":"q","observed_at":stamp,"total":45,"total_updated_at":stamp}
        r=inspect(x,NOW)["NCAAF"]
        self.assertEqual(r["counts"]["verified_markets"],1)
        self.assertIn("unverified_market",[i["kind"] for i in r["issues"]])


if __name__=="__main__":
    unittest.main()
