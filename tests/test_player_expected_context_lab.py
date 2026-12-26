import unittest
import numpy as np
from research.player_opportunity_context.safeguards import chronological_masks, validate_report, MARKETS

class TestResearchGuards(unittest.TestCase):
    def test_strict_week_cutoff_with_season_rollover(self):
        prior, target=chronological_masks([2025,2026,2026,2026],[18,3,4,5],2026,4)
        self.assertEqual(prior.tolist(),[True,True,False,False])
        self.assertEqual(target.tolist(),[False,False,True,False])

    def test_invalid_research_publication_rejected(self):
        good={"research_only":True,"production_changed":False,"automatic_promotion":False,
              "markets":{m:{"recent_weekly_refit":[{"training_rows":100,"paired_rows":2,"scores":[2,1,50]}]} for m in MARKETS}}
        self.assertIs(validate_report(good),good)
        for flag,value in [("research_only",False),("production_changed",True),("automatic_promotion",True)]:
            with self.assertRaises(ValueError):validate_report({**good,flag:value})
        with self.assertRaises(ValueError):validate_report({**good,"markets":{}})
        bad={**good,"markets":{**good["markets"],"carries":{"recent_weekly_refit":[{"training_rows":50,"paired_rows":1,"scores":[2,1,50]}]}}}
        with self.assertRaises(ValueError):validate_report(bad)
if __name__=="__main__":unittest.main()
