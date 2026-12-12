from datetime import datetime
import unittest

from nfl_schedule_context import context, grades, POLICIES, ET


class ScheduleFeatureTest(unittest.TestCase):
    def test_early_eastern_kickoff_is_ten_am_for_pacific_team(self):
        g={"home_team":"NE","away_team":"SEA","home_rest":"7","away_rest":"6","div_game":"0"}
        k=datetime(2026,10,4,13,tzinfo=ET)
        rest,body,road=context(g,k,[],[(3,20,23,True,k)])
        self.assertEqual(rest[:4],[7,6,0,1])
        self.assertEqual(body[:3],[3,3,2])
        self.assertEqual(road,[1,0,1,3])

    def test_arizona_time_zone_does_not_follow_east_coast_dst(self):
        g={"home_team":"NE","away_team":"ARI","home_rest":"7","away_rest":"7","div_game":"0"}
        monthly=[context(g,datetime(2026,m,12,13,tzinfo=ET),[],[])[1][0] for m in (9,12)]
        self.assertEqual(monthly,[3,2])

    def test_no_line_from_wrong_kickoff_and_push_is_not_a_loss(self):
        k=datetime(2026,10,4,13,tzinfo=ET)
        row=(2026,5,k,"G","NE","SEA",(3,43),{})
        preds={p:[(row,(4,43))] for p in POLICIES}
        mismatch=k.replace(hour=14)
        self.assertEqual(grades(preds,{"G":(mismatch,"NE","SEA",{0:-3})})["body_clock"]["verified_dk_spread_n_hit_push"],[0,0,0])
        self.assertEqual(grades(preds,{"G":(k,"NE","SEA",{0:-3})})["body_clock"]["verified_dk_spread_n_hit_push"],[1,0,1])
