import math
import random
import unittest
from college import simulate as s


def sample(lines):
    p={"home_margin":3,"total":45}
    return {"id":"23","kickoff":"2026-12-20T05:00:00+00:00","lines":lines,"regular":p,"ml":p}


def cal(pairs):
    return {"error_season":2025,
            "models":{k:{"pooled":pairs,"groups":[[],[],[],[]]} for k in ("regular","ml")}}


class Simulations(unittest.TestCase):
    def test_10000_deterministic_draws_and_nonoverlap(self):
        r=sample({"home_spread":-4.5,"total":45.5,"source":"DraftKings via ParlayAPI"})
        data=cal([[2,3],[-7,-12],[13,8],[-2,-1]])
        a=s.simulate(r,data,"FBS")
        self.assertEqual(a,s.simulate(r,data,"FBS"))
        self.assertEqual(a["draws"],10000)
        for model in a["models"].values():
            for m in ("winner","spread","total"):self.assertEqual(sum(model[m].values()),10000)
            self.assertEqual(model["winner"]["push"],0)
            self.assertEqual(model["spread"]["push"],0)
            self.assertEqual(model["total"]["push"],0)

    def test_push_is_separate_for_whole_point_lines(self):
        r=sample({"home_spread":-3,"total":45})
        a=s.simulate(r,cal([[0,0]]),"FBS",10)
        for m in a["models"].values():
            self.assertEqual(m["winner"]["home"],10)
            self.assertEqual(m["spread"]["push"],10)
            self.assertEqual(m["total"]["push"],10)

    def test_no_odds_no_panel_and_moneyline_only_not_fake_spread(self):
        c=cal([[0,0]])
        self.assertIsNone(s.simulate(sample({}),c,"FBS"))
        r=s.simulate(sample({"home_moneyline":-120,"away_moneyline":105}),c,"FBS",10)
        self.assertNotIn("spread",r["models"]["ml"])
        self.assertNotIn("total",r["models"]["ml"])

    def test_espn_display_line_is_used_and_finite_values_only(self):
        r=sample({})
        r["display_lines"]={"display_only":True,"source":"DraftKings via ESPN","total":45,"home_spread":math.nan}
        a=s.simulate(r,cal([[0,0]]),"FBS",10)
        self.assertEqual(a["source"],"DraftKings via ESPN")
        self.assertEqual(a["line"],{"total":45})
        self.assertNotIn("spread",a["models"]["ml"])

    def test_overtime_not_always_home_and_scores_are_nonnegative(self):
        rng=random.Random(26)
        scores=[s.draw_scores(0,0,[[0,0]],"NCAAM",rng) for _ in range(100)]
        self.assertTrue(all(h!=a and min(h,a)>=0 for h,a in scores))
        self.assertTrue(any(h>a for h,a in scores))
        self.assertTrue(any(h<a for h,a in scores))

    def test_market_source_and_model_predictions_unchanged(self):
        from unittest.mock import patch
        r=sample({"home_spread":3.5})
        feed={"league":"FBS","upcoming":[r]}
        with patch.object(s,"read_calibration",return_value={"FBS":cal([[0,0]])}):
            s.attach(feed)
        self.assertEqual(r["regular"],{"home_margin":3,"total":45})
        self.assertEqual(r["lines"],{"home_spread":3.5})
        self.assertIn("simulation",r)
