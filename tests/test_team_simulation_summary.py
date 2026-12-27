import unittest
import copy, json, tempfile
from pathlib import Path
from datetime import timedelta
from college.score_draw_summary import summary
from tools.review_team_simulation_summary import aggregate, outcome, reliability, summarize_bins, college, nfl
from test_simulation_receipts import Receipts, NOW, ago
from live.game_simulation_receipts import receipt

class TeamSimulationSummary(unittest.TestCase):
    def test_median_and_mode(self):
        s=summary([(10,20),(10,22),(14,20),(20,30)])
        self.assertEqual(s["median"]["total"],33)
        self.assertEqual(s["mode"]["home"],10)
        self.assertIsNone(s["score_pair_mode"])
    def test_exact_pregame_receipt_adds_both_models(self):
        fixture=Receipts();fixture.setUp()
        r=receipt(fixture.lock,fixture.feed,NOW)
        self.assertEqual(r["score_draw_summaries"]["regular"],fixture.feed["games"][0]["score_draw_summary"])
        self.assertEqual(set(r["score_draw_summaries"]),{"regular","ml"})
        self.assertIn("margin",r["score_draw_summaries"]["ml"]["median"])
    def test_historical_majority_without_numeric_median(self):
        rows=[("g","regular","total",45.5,(25,20,5,45),{"majority":1},(30,20)),
              ("h","regular","total",44,(22,22,0,44),{"majority":-1},(23,21)),
              ("i","regular","total",45,(22,20,2,42),{"majority":0},(21,20))]
        m=next(r for r in aggregate(rows) if r["method"]=="majority")
        self.assertEqual(m["paired"],3)
        self.assertEqual(m["projection"]["miss"],1)
        self.assertEqual(m["simulation"]["hit"],1)
        self.assertEqual(m["simulation"]["no_pick"],1)
        self.assertEqual(m["simulation"]["push"],1)
        self.assertIsNone(m["simulation_mae"])
        self.assertEqual(m["disagreements"],3)
    def test_paired_and_missing_and_push(self):
        rows=[("g","regular","spread",-3,(25,20,5,45),{"median":{"margin":1}},(23,20)),
              ("h","regular","spread",-3,(22,20,2,42),{},(21,20)),
              ("i","regular","spread",-3,(22,20,2,42),{"median":{"margin":4}},None)]
        m=next(r for r in aggregate(rows) if r["method"]=="median")
        self.assertEqual((m["paired"],m["pending"],m["missing"]),(1,1,1))
        self.assertEqual(outcome(3,3,3),"push")
        self.assertEqual(outcome(3,4,3),"no_pick")


    def test_reliability_keeps_push_pending_no_pick_and_missing_separate(self):
        def row(g,c,actual,prices=None):
            e={"raw_counts":c}
            if prices:e["prices"]=prices
            return (g,"regular","winner",0,(22,20,2,42),e,actual)
        rows=[row("h",(6300,2700,1000),(20,10),[-150,130]),
              row("a",(3000,7000,0),(20,10),[-150,130]),
              row("tie",(3000,7000,0),(20,20)),
              row("pending",(3000,7000,0),None),
              row("coin",(5000,5000,0),(20,10)),
              row("allpush",(0,0,10000),(20,10))]
        r=next(r for r in reliability(rows,{"games":8,"winner":7,"spread":5,"total":6}) if r["market"]=="winner" and r["model"]=="regular")
        self.assertEqual((r["hits"],r["decisive_picks"],r["brier_n"]),(1,2,3))
        self.assertAlmostEqual(r["brier"],(.09+.49+.25)/3,places=5)
        self.assertEqual((r["actual_push"],r["pending_or_unmatched_final"],r["no_pick"],r["no_decisive_simulations"],r["missing_exact_receipt"],r["market_not_locked"]),(1,1,1,1,1,1))
        self.assertEqual(r["priced_n"],2)
        self.assertAlmostEqual(r["average_break_even"],(.6+100/230)/2,places=4)
        self.assertTrue(r["small_sample"])
        self.assertEqual(sum(b["n"] for b in r["bins"]),2)
        self.assertTrue(all(b["small_sample"] for b in r["bins"]))

    def test_reliability_bin_edges_and_interval(self):
        b=summarize_bins([(p,1) for p in (.5,.55,.6,.65,.7,.75,.8,.9,1)])
        self.assertEqual([x["n"] for x in b],[1,1,1,1,1,1,1,2])
        self.assertLess(b[0]["wilson_95"][0],.5)
        self.assertEqual(b[0]["wilson_95"][1],1)

    def test_college_reliability_rejects_stale_or_post_tip_receipts(self):
        base={"teams":["home","away"],"kickoff":ago(0),"final":[75,70],
              "markets":{"winner":{"captured":ago(35),"quote":{"event_id":"x","quoted":ago(40),"observed":ago(38),"values":[-110,130]},
              "models":{"regular":[3,145]},"simulation":{"draws":10000,"forecast_at":ago(60),"simulated_at":ago(30),"models":{"regular":{"home":6300,"away":2700,"push":1000}}}}}}
        records={"valid":base}
        for gid in ("late","stale","badprice","badteams"):
            r=copy.deepcopy(base);records[gid]=r
            if gid=="late":r["markets"]["winner"]["simulation"]["simulated_at"]=ago(0)
            elif gid=="stale":r["markets"]["winner"]["quote"]["quoted"]=ago(300)
            elif gid=="badprice":r["markets"]["winner"]["quote"]["values"][0]=0
            else:r["teams"]=["home","home"]
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);folder=root/"research/ncaa/live/college-football";folder.mkdir(parents=True)
            (folder/"2026.json").write_text(json.dumps({"records":records}))
            rows=list(college(root,"college-football"))
        self.assertEqual(len(rows),1)
        self.assertTrue(rows[0][0].endswith(":valid"))
        self.assertEqual(rows[0][5]["prices"],[-110,130])

    def test_nfl_reliability_requires_exact_quote_and_final_identity(self):
        f=Receipts();f.setUp()
        l={**f.lock,"projected_margin_home":3.5,"projected_total":43.9}
        l["pregame_simulation"]=receipt(l,f.feed,NOW)
        final={**l,"home_score":24,"away_score":20}
        wrong=copy.deepcopy(l);wrong["pregame_simulation"]["quotes"]["spread"]["value"]=-4
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);data=root/"data";data.mkdir()
            def rows(lock,grade):
                (data/"game-official-pregame-locks.json").write_text(json.dumps({"records":[lock]}))
                (data/"game-official-results.json").write_text(json.dumps({"rows":[grade]}))
                return list(nfl(root))
            self.assertEqual(len(rows(l,final)),6)
            self.assertFalse(any(r[2]=="spread" for r in rows(wrong,final)))
            self.assertTrue(all(r[-1] is None for r in rows(l,{**final,"home":"PIT"})))
