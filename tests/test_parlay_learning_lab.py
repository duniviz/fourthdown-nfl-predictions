import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import json
from datetime import datetime, timezone, timedelta
from tools.parlay_learning_lab import leg, combos, Learner, replay, signature, run

def rows(i, actual=20):
    gid=f"2026_{i:02}_HOU_PHI"
    return [leg(gid,n,t,"receiving_yards",25,24,19.5,actual) for n,t in (("a","HOU"),("b","HOU"),("c","PHI"))]

def games(n, actual=20):
    return {str(i):{"week":(2026,i),"kickoff":datetime(2026,9,1,tzinfo=timezone.utc)+timedelta(days=7*i),"legs":rows(i,actual)} for i in range(1,n+1)}

class TestParlayLearning(unittest.TestCase):
    def test_agreement_and_half_points(self):
        self.assertIsNone(leg("2026_01_HOU_PHI","a","HOU","receiving_yards",25,10,19.5))
        self.assertIsNone(leg("2026_01_HOU_PHI","a","HOU","receiving_yards",25,24,20))
        self.assertIsNone(leg("2026_01_HOU_PHI","a","NYG","receiving_yards",25,24,19.5))
    def test_distinct_player(self):
        r=rows(1);r[1]["player"]="a"
        self.assertEqual(combos(r),[])
    def test_min_matching_games(self):
        c=combos(rows(10))[0]
        self.assertIsNone(Learner(games(7)).estimate(c))
        estimate=Learner(games(8)).estimate(c)
        self.assertEqual(estimate["training_games"],8)
        self.assertGreater(estimate["probability"],estimate["independent"])
        self.assertLessEqual(estimate["probability"],1)
        self.assertAlmostEqual(sum(estimate["distribution"]),1)
        self.assertAlmostEqual(estimate["distribution"][7],estimate["probability"],places=6)
    def test_same_team_relationship(self):
        c=rows(10);c[2]["team"]="HOU"
        self.assertIsNone(Learner(games(12)).estimate(c))
    def test_holdout_excludes_future(self):
        h=games(10)
        result=replay(h)
        self.assertEqual(result["games"],2)
        h["10"]["legs"]=rows(10,0)
        changed=replay(h)
        self.assertEqual(result["rows"][0],changed["rows"][0])
        self.assertEqual(result["rows"][1]["joint"],changed["rows"][1]["joint"])
        self.assertNotEqual(result["rows"][1]["outcome"],changed["rows"][1]["outcome"])

    def test_freeze_once_and_grade_only_after_final(self):
        now=datetime(2026,12,24,12,tzinfo=timezone.utc)
        hist=games(8)
        l=rows(12)
        for x in l:
            del x["actual"];del x["hit"]
        gid=l[0]["game_id"]
        kickoff=now+timedelta(hours=2)
        current={gid:{"kickoff":kickoff.isoformat(),"home":"PHI","away":"HOU","legs":l}}
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch("tools.parlay_learning_lab.historic",return_value=(hist,{})),patch("tools.parlay_learning_lab.live",return_value=current):
                a=run(root,now)
                self.assertEqual(a["prospective"]["frozen"],1)
                archive=(root/"lab/data/parlay-learning-snapshots.json").read_text()
                run(root,now+timedelta(minutes=1))
                self.assertEqual((root/"lab/data/parlay-learning-snapshots.json").read_text(),archive)
            actual={(gid,x["player"],x["market"]):20 for x in l}
            with patch("tools.parlay_learning_lab.historic",return_value=(hist,actual)),patch("tools.parlay_learning_lab.live",return_value={}):
                self.assertEqual(run(root,kickoff+timedelta(hours=1))["prospective"]["graded"],0)
                self.assertEqual(run(root,kickoff+timedelta(hours=9))["prospective"]["hits"],1)

if __name__=="__main__":unittest.main()
