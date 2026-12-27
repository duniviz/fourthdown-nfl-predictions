import unittest
from college.score_draw_summary import summary
from tools.review_team_simulation_summary import aggregate, outcome
from test_simulation_receipts import Receipts, NOW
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
