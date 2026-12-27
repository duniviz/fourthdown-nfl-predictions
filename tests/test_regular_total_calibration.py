import copy
import unittest
from datetime import datetime,timezone
from live.publish_regular_total import apply,training,VERSION
from live.simulate import simulate_games

NOW=datetime(2026,12,27,20,0,tzinfo=timezone.utc)
def fixture():
    kick="2026-12-28T01:20:00+00:00"; stamp=NOW.isoformat()
    g={"game_id":"target","season":2026,"week":16,"home":"DAL","away":"JAX",
       "kickoff_utc":kick,"projected_total":44.0,"projected_margin_home":-2.0,
       "projected_home_score":21.0,"projected_away_score":23.0,
       "predicted_winner":"JAX","game_ml_shadow":{"markets":{"game_total":{"active":False,"candidate":47}}}}
    quote={"bookmaker":"draftkings","home":"DAL","away":"JAX","commence_time":kick,
           "total":55.5,"home_spread":3.5,"total_last_verified_at_utc":"2026-12-27T19:59:00+00:00",
           "total_observed_at_utc":"2026-12-27T19:59:01+00:00"}
    prior={"game_id":"prior","season":2026,"week":15,"kickoff_utc":"2026-12-20T18:00:00+00:00",
           "lock_status":"official","projected_total":44.0,"dk_total":55.5,
           "forecast_at_utc":"2026-12-20T16:00:00+00:00","dk_at_utc":"2026-12-20T17:00:00+00:00"}
    final={**prior,"home_score":32,"away_score":30}
    return {"generated_at_utc":stamp,"games":[g]},{"games":[{**g,"published_at_utc":stamp}]},[prior],[final],[quote]

class TestRegularTotalBand(unittest.TestCase):
    def test_exact_prior_and_scores(self):
        d,h,l,f,q=fixture();before=copy.deepcopy(d["games"][0]);old=copy.deepcopy(h["games"][0])
        h["games"].insert(0,{**old,"published_at_utc":"2026-12-22T12:00:00+00:00"})
        archived=copy.deepcopy(h["games"][0])
        self.assertEqual(apply(d,h,l,f,q,NOW),1)
        g=d["games"][0]; meta=g["regular_total_calibration"]
        self.assertEqual(meta["version"],VERSION);self.assertEqual(meta["sample_games"],1)
        self.assertEqual(meta["delta"],1.0);self.assertEqual(g["projected_total"],45.0)
        for k in ("projected_margin_home","predicted_winner","game_ml_shadow"): self.assertEqual(g[k],before[k])
        self.assertEqual(h["games"][0],archived)
        self.assertEqual(h["games"][1]["projected_total"],45.0)
        first=copy.deepcopy(d)
        self.assertEqual(apply(d,h,l,f,q,NOW),0);self.assertEqual(d,first)
        base=simulate_games([before],q)[0]; adjusted=simulate_games([g],q)[0]
        for key in ("winner","spread"):self.assertEqual(base["raw_counts"][key],adjusted["raw_counts"][key])
        self.assertNotEqual(base["raw_counts"]["total"],adjusted["raw_counts"]["total"])
        self.assertEqual(base["margin_home_p10"],adjusted["margin_home_p10"])
        self.assertEqual(base["margin_home_p90"],adjusted["margin_home_p90"])
        self.assertEqual(adjusted["forecast_points"],[21.5,23.5])
    def test_guard(self):
        for kind in ("locked","wrong_kick","future_quote","missing_quote","stale_quote","same_week","active","disabled"):
            d,h,l,f,q=fixture();g=d["games"][0]
            if kind=="locked":l.append({**g,"lock_status":"official"})
            elif kind=="wrong_kick":q[0]["commence_time"]="2026-12-28T01:30:00+00:00"
            elif kind=="future_quote":q[0]["total_observed_at_utc"]="2026-12-27T20:00:01+00:00"
            elif kind=="missing_quote":q[0].pop("total_last_verified_at_utc")
            elif kind=="stale_quote":q[0]["total_last_verified_at_utc"]="2026-12-25T18:00:00+00:00"
            elif kind=="same_week":l[0]["week"]=16
            elif kind=="active":g["game_ml_shadow"]["markets"]["game_total"]["active"]=True
            previous=copy.deepcopy(d)
            self.assertEqual(apply(d,h,l,f,q,NOW,enabled=kind!="disabled"),0,kind)
            self.assertEqual(d,previous,kind)
    def test_prior_adjusted_lock_uses_original_baseline(self):
        d,h,l,f,q=fixture();l[0].update(projected_total=45.0,regular_total_calibration={"version":VERSION,"base_total":44.0,"delta":1.0})
        self.assertEqual(training(l,f,2026,16)["high"],[18])
        l[0]["regular_total_calibration"]["delta"]=2.0
        self.assertEqual(training(l,f,2026,16)["high"],[])
    def test_negative_shift_preserves_margins_and_nonnegative_scores(self):
        d,h,l,f,q=fixture();q[0]["total"]=40; l[0]["dk_total"]=40;f[0]["dk_total"]=40
        f[0]["home_score"]=10;f[0]["away_score"]=10
        before=copy.deepcopy(d["games"][0])
        self.assertEqual(apply(d,h,l,f,q,NOW),1)
        g=d["games"][0];self.assertLess(g["projected_total"],before["projected_total"])
        x,y=simulate_games([before],q)[0],simulate_games([g],q)[0]
        self.assertEqual(x["raw_counts"]["winner"],y["raw_counts"]["winner"])
        self.assertEqual(x["raw_counts"]["spread"],y["raw_counts"]["spread"])
        self.assertLess(y["total_median"],x["total_median"])

if __name__=="__main__":unittest.main()
