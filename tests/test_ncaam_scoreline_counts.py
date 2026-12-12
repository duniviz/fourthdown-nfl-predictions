import json
from pathlib import Path
import unittest

from tools.build_ncaam_scoreline_counts import frequencies


class HistoricalScoreCountTest(unittest.TestCase):
    def test_completed_score_shapes_and_conflict_rejection(self):
        header="Season,DayNum,WTeamID,LTeamID,WScore,LScore\n"
        regular=header+"2026,20,1,2,75,69\n2026,21,1,2,75,75\n2016,20,1,2,50,49\n2025,21,1,2,60,59\n"
        tournament=header+"2026,20,1,2,75,69\n2025,21,2,1,60,59\n2025,22,2,1,60,59\n"
        result=frequencies((regular,tournament))
        self.assertEqual(result["games"],2)
        self.assertEqual(result["points"],{59:1,60:1,69:1,75:1})
        self.assertEqual(result["pairs"],[[59,60,1],[69,75,1]])

    def test_checked_in_counts_are_self_consistent(self):
        data=json.loads(Path("data/college-basketball-scoreline-counts.json").read_text())
        n=data["games"]
        self.assertGreater(n,45000)
        self.assertEqual(n,sum(data["season_games"].values()))
        self.assertEqual(n,sum(k for _,_,k in data["pairs"]))
        self.assertEqual(2*n,sum(data["points"].values()))
        self.assertTrue(all(a<b and v>0 for a,b,v in data["pairs"]))


if __name__=="__main__":
    unittest.main()
