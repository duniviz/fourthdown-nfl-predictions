import copy
from datetime import datetime, timedelta, timezone
import unittest

from college.simulation_receipts import preserve as college_preserve
from college.market_trial import snapshot
from live.game_simulation_receipts import preserve as nfl_preserve, receipt
from live.simulate import simulate_games

START=datetime(2026,12,15,1,tzinfo=timezone.utc)
def ago(n): return (START-timedelta(minutes=n)).isoformat()
NOW=START-timedelta(minutes=25)


class Receipts(unittest.TestCase):
    def test_college_only_same_receipt_and_prediction(self):
        lines={"source":"DraftKings via ParlayAPI","event_id":"dk-event","observed_at":ago(40),
               "total_updated_at":ago(42),"home_spread_updated_at":ago(42),
               "home_spread":-4.5,"total":44.5}
        even={"over":5000,"under":5000,"push":0}
        ats={"home":6000,"away":4000,"push":0}
        row={"id":"g","kickoff":ago(0),"lines":lines,
             "regular":{"home_margin":7,"total":48},"ml":{"home_margin":5,"total":46},
             "simulation":{"source":lines["source"],"draws":10000,"method":1,"error_season":2025,
                           "line":{"home_spread":-4.5,"total":44.5},
                           "models":{"regular":{"total":even,"spread":ats},"ml":{"total":even,"spread":ats}}}}
        def lock(m):
            return {"captured":ago(39),"quote":snapshot(lines,m,START,NOW),
                    "models":{"regular":[7,48],"ml":[5,46]}}
        locks={"g":{"kickoff":ago(0),"markets":{"total":lock("total"),"spread":lock("spread")}}}
        old=copy.deepcopy(locks)
        feed={"generated_at":ago(55),"upcoming":[row]}
        college_preserve(feed,locks,START-timedelta(minutes=45),NOW)
        self.assertEqual(ats,locks["g"]["markets"]["spread"]["simulation"]["models"]["ml"])
        self.assertEqual(even,locks["g"]["markets"]["total"]["simulation"]["models"]["regular"])
        college_preserve(feed,locks,START-timedelta(minutes=43),NOW+timedelta(minutes=1))
        self.assertEqual(NOW.isoformat(),locks["g"]["markets"]["total"]["simulation"]["simulated_at"])
        for corrupt in ("quoted","event_id"):
            other=copy.deepcopy(old)
            other["g"]["markets"]["total"]["quote"][corrupt]="different"
            college_preserve(feed,other,START-timedelta(minutes=45),NOW)
            self.assertNotIn("simulation",other["g"]["markets"]["total"])
        for since, instant in ((START-timedelta(minutes=35),NOW),(START-timedelta(minutes=45),START)):
            other=copy.deepcopy(old)
            college_preserve(feed,other,since,instant)
            self.assertNotIn("simulation",other["g"]["markets"]["total"])
        no_model=copy.deepcopy(old); row["ml"]["total"]=46.1
        college_preserve(feed,no_model,START-timedelta(minutes=45),NOW)
        self.assertNotIn("ml",no_model["g"]["markets"]["total"]["simulation"]["models"])

    def setUp(self):
        self.lock={"game_id":"2026_15_PIT_JAX","home":"JAC","away":"PIT",
                   "kickoff_utc":ago(0),"forecast_at_utc":ago(60),"captured_at_utc":ago(30),
                   "projected_home_score":23.7,"projected_away_score":20.2,
                   "source":"DraftKings","lock_status":"official","dk_home_spread":-3.5,"dk_total":42.5}
        q={"bookmaker":"draftkings","home":"JAC","away":"PIT","commence_time":ago(0),
           "home_spread":-3.5,"total":42.5,"updated_at_utc":ago(58),"observed_at_utc":ago(57)}
        for field in ("home_spread","total"):
            self.lock[f"dk_{field}_updated_at_utc"]=ago(58)
            self.lock[f"dk_{field}_observed_at_utc"]=ago(57)
        self.lock["game_ml_card_evidence"]={key:{
            "game_id":self.lock["game_id"],"player_id":"GAME","market":key,"kickoff_utc":ago(0),
            "source_forecast_at_utc":ago(60),"generated_at_utc":ago(53),"published_at_utc":ago(52),
            "selected":{"model":"ridge"},"predictions":{"ridge":v},"source_commit":"example"
        } for key,v in (("game_margin_home",8.3),("game_total",44.3))}
        self.feed={"generated_at_utc":ago(50),"forecast_generated_at_utc":ago(60),
                   "games":simulate_games([self.lock],[q])}

    def test_nfl_exact_real_counts_and_browser_ml(self):
        r=receipt(self.lock,self.feed,NOW)
        self.assertEqual(r["winner_estimate_method"],"nfl-ot-winner-v1")
        for market in ("winner","spread","total"):
            for model in ("regular","ml"):
                self.assertEqual(10000,sum(r["models"][model][market].values()))
        self.assertEqual(self.feed["games"][0]["raw_counts"],r["models"]["regular"])
        self.assertEqual(42.5,r["quotes"]["total"]["value"])
        self.assertEqual(ago(57),r["quotes"]["spread"]["observed"])
        other={**self.lock,"dk_total_observed_at_utc":ago(29)}
        self.assertNotIn("total",receipt(other,self.feed,NOW)["models"]["ml"])
        self.assertIsNone(receipt(self.lock,self.feed,START))
        self.assertIsNone(receipt(self.lock,{**self.feed,"forecast_generated_at_utc":ago(61)},NOW))

    def test_nfl_newer_locked_total_is_simulated_without_touching_other_markets(self):
        original = receipt(self.lock,self.feed,NOW)
        untouched = copy.deepcopy(self.feed)
        new_lock = {**self.lock,"dk_total":46.0,
                    "dk_total_updated_at_utc":ago(33),"dk_total_observed_at_utc":ago(32)}
        expected = simulate_games([self.lock],[{"bookmaker":"draftkings",
                 "home":"JAC","away":"PIT","commence_time":ago(0),"total":46.0}])[0]
        result = receipt(new_lock,self.feed,NOW)
        self.assertEqual(NOW.isoformat(),result["total_simulated_at"])
        self.assertEqual({"value":46.0,"quoted":ago(33),"observed":ago(32)},result["quotes"]["total"])
        self.assertEqual(expected["raw_counts"]["total"],result["models"]["regular"]["total"])
        self.assertEqual(self.feed,untouched)
        for model in ("regular","ml"):
            self.assertEqual(10000,sum(result["models"][model]["total"].values()))
            for market in ("winner","spread"):
                self.assertEqual(original["models"][model][market],result["models"][model][market])
        for invalid in ({"source":"unverified"},{"dk_total_updated_at_utc":None},
                        {"dk_total_observed_at_utc":ago(61)},{"dk_total_observed_at_utc":ago(29)}):
            row=receipt({**new_lock,**invalid},self.feed,NOW)
            self.assertNotIn("total",row["quotes"])
        self.assertIsNone(receipt(new_lock,self.feed,START))

    def test_nfl_newer_spread_quote_matches_exact_lock_even_when_price_unchanged(self):
        original = receipt(self.lock,self.feed,NOW)
        untouched = copy.deepcopy(self.feed)
        # As in TB–ATL, the number is unchanged but the lock-time observation
        # differs. Preserve the original forecast and draw distribution.
        for spread in (-3.5, 3.0, 0.0):
            with self.subTest(spread=spread):
                new = {**self.lock,"dk_home_spread":spread,
                       "dk_home_spread_updated_at_utc":ago(33),
                       "dk_home_spread_observed_at_utc":ago(32)}
                q = {"bookmaker":"draftkings","home":"JAC","away":"PIT","commence_time":ago(0),
                     "home_spread":spread,"total":42.5,
                     "home_spread_last_verified_at_utc":ago(33),
                     "home_spread_observed_at_utc":ago(32),
                     "total_last_verified_at_utc":ago(58),
                     "total_observed_at_utc":ago(57)}
                expected_feed = {"generated_at_utc":ago(31),"forecast_generated_at_utc":ago(60),
                                 "games":simulate_games([self.lock],[q])}
                expected = receipt(new,expected_feed,NOW)
                actual = receipt(new,self.feed,NOW)
                self.assertEqual({"value":spread,"quoted":ago(33),"observed":ago(32)},actual["quotes"]["spread"])
                self.assertEqual(NOW.isoformat(),actual["spread_simulated_at"])
                self.assertNotIn("total_simulated_at",actual)
                for model in ("regular","ml"):
                    self.assertEqual(expected["models"][model]["spread"],actual["models"][model]["spread"])
                    self.assertEqual(10000,sum(actual["models"][model]["spread"].values()))
                    self.assertEqual(original["models"][model]["winner"],actual["models"][model]["winner"])
                    self.assertEqual(original["models"][model]["total"],actual["models"][model]["total"])
                if spread == 0:
                    self.assertEqual(actual["models"]["regular"]["winner"],actual["models"]["regular"]["spread"])
                    self.assertEqual(actual["models"]["ml"]["winner"],actual["models"]["ml"]["spread"])
        self.assertEqual(self.feed,untouched)

    def test_nfl_refreshes_both_exact_quotes_and_rejects_bad_spread_evidence(self):
        new = {**self.lock,"dk_home_spread":2.5,"dk_total":46.5,
               "dk_home_spread_updated_at_utc":ago(33),"dk_home_spread_observed_at_utc":ago(32),
               "dk_total_updated_at_utc":ago(34),"dk_total_observed_at_utc":ago(31)}
        actual = receipt(new,self.feed,NOW)
        for market in ("spread","total"):
            self.assertEqual(NOW.isoformat(),actual[market+"_simulated_at"])
            for model in ("regular","ml"):
                self.assertEqual(10000,sum(actual["models"][model][market].values()))
        for invalid in ({"source":"unverified"},{"dk_home_spread_updated_at_utc":None},
                        {"dk_home_spread_observed_at_utc":ago(61)},{"dk_home_spread_observed_at_utc":ago(29)},
                        {"dk_home_spread_updated_at_utc":ago(31)},{"dk_home_spread_updated_at_utc":ago(200)},
                        {"dk_home_spread":None}):
            row=receipt({**new,**invalid},self.feed,NOW)
            self.assertNotIn("spread",row["quotes"])
            for model in row["models"]:
                self.assertNotIn("spread",row["models"][model])
        self.assertIsNone(receipt(new,self.feed,START))
        prior=copy.deepcopy(new)
        nfl_preserve([new],[prior],self.feed,lambda:NOW)
        self.assertNotIn("pregame_simulation",new)

    def test_nfl_refuses_to_attach_recomputed_spread_to_different_draw_distribution(self):
        new = {**self.lock,"dk_home_spread":2.5,"dk_home_spread_updated_at_utc":ago(33),
               "dk_home_spread_observed_at_utc":ago(32)}
        feed=copy.deepcopy(self.feed)
        win=feed["games"][0]["raw_counts"]["winner"]
        win["home"] += 1
        win["away"] -= 1
        row=receipt(new,feed,NOW)
        self.assertNotIn("spread",row["quotes"])
        self.assertNotIn("spread",row["models"]["regular"])

    def test_nfl_no_backfill_and_missing_ml_does_not_erase_regular(self):
        row=copy.deepcopy(self.lock)
        row["game_ml_card_evidence"]["game_total"]["published_at_utc"]=ago(29)
        nfl_preserve([row],[self.lock],self.feed,lambda:NOW)
        self.assertNotIn("pregame_simulation",row)
        nfl_preserve([row],[{**self.lock,"lock_status":"early_pregame"}],self.feed,lambda:NOW)
        self.assertEqual(["regular"],list(row["pregame_simulation"]["models"]))


if __name__=="__main__":
    unittest.main()
