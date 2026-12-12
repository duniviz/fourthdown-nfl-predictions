from datetime import datetime, timezone
import unittest

from college_basketball.project import Game
from ncaam_training_window_study import score, training_rows


def row(year, margin=10, points=150):
    actual=((points+margin)//2,(points-margin)//2)
    return Game(str(year),year,datetime(2020,1,1,tzinfo=timezone.utc),"H","A",False,actual), [], (0.,0.)


class TrainingWindowTest(unittest.TestCase):
    def test_training_stops_before_holdout(self):
        r=[row(y) for y in (1984,1985,2002,2003,2013,2014,2020,2021,2026,2027,2028)]
        actual={p:[v[0].season for v in training_rows(r,2027,p)] for p in ("full_1985","box_2003","recent_2014","rolling_six")}
        self.assertEqual(actual,{
            "full_1985":[1985,2002,2003,2013,2014,2020,2021,2026],
            "box_2003":[2003,2013,2014,2020,2021,2026],
            "recent_2014":[2014,2020,2021,2026],"rolling_six":[2021,2026]})
    def test_paired_winners_and_separate_score_error(self):
        r=[row(y) for y in (2022,2023,2024)]
        out=score(r,[(4,153),(-2,140),(0,148)],[{"home_margin":1,"total":152}]*3)
        self.assertEqual((out["prediction_pairs"],out["winner_pairs"]),(3,2))
        self.assertEqual((out["full_winners"],out["policy_winners"]),(2,1))
        self.assertEqual((out["full_only"],out["policy_only"]),(1,0))
        self.assertEqual(out["full_total_mae"],2)
        self.assertEqual(out["policy_total_mae"],5)

if __name__=="__main__":
    unittest.main()
