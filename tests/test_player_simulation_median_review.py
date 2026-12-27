import unittest
from datetime import datetime, timezone
from tools.player_simulation_median_review import evidence,grade
from live.simulate import unique_mode

class MedianResearch(unittest.TestCase):
    def setUp(self):
        self.k="2026-12-30T20:00:00Z"; self.t="2026-12-30T19:30:00Z"; self.s="2026-12-30T19:40:00Z"
        self.now=datetime.fromisoformat(self.s.replace("Z","+00:00"))
        self.row={"game_id":"g","player_id":"p","market":"player_pass_yds","projection":230.2,"dk_line":225.5,"kickoff":self.k,"captured_at":self.t,"saved_at_utc":self.s,"dk_captured_at":self.t,"dk_provider_updated_at_utc":self.t}
        self.p={"game_id":"g","player_id":"p","stat_key":"passing_yards","projection":230.2,"player_ml_shadow":{"candidate":225.9}}
        self.feed={"generated_at_utc":self.t,"players":[self.p]}
        self.sim={"generated_at_utc":self.s,"player_forecast_generated_at_utc":self.t,"players":[{"game_id":"g","player_id":"p","stat_key":"passing_yards","mean_projection":230.2,"median":223.3,"simulations":10000,"ml_candidate_projection":225.9,"ml_median":220.7,"ml_simulations":10000}]}
    def test_capture_and_grade(self):
        evidence([self.row],self.sim,self.feed,{}, {},self.now)
        self.assertEqual(self.row["simulation_research_evidence"]["models"]["ml"]["median"],220.7)
        report=grade([self.row],[{"game_id":"g","player_id":"p","stat_key":"passing_yards","actual":215}],[{"game_id":"g","kickoff_utc":self.k,"home_score":17,"away_score":14}])
        self.assertEqual(len(report["groups"]),2)
        for row in report["groups"]:
            self.assertEqual(row["point"]["miss"],1)
            self.assertEqual(row["median"]["hit"],1)
            self.assertEqual(row["disagree"],{"paired":1,"point_hits":0,"alternative_hits":1})
    def test_no_postkickoff_or_unproven_lineage(self):
        evidence([self.row],self.sim,self.feed,{}, {},datetime.fromisoformat(self.k.replace("Z","+00:00")))
        self.assertNotIn("simulation_research_evidence",self.row)
        self.sim.pop("player_forecast_generated_at_utc")
        evidence([self.row],self.sim,self.feed,{}, {},self.now)
        self.assertNotIn("simulation_research_evidence",self.row)
    def test_mode_ties(self):
        self.assertIsNone(unique_mode([1,1,2,2]))
        self.assertEqual(unique_mode([1,1,2]),1)
if __name__=="__main__":unittest.main()
