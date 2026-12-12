from datetime import datetime,timezone
import unittest

from college_basketball.project import Game
from tools.ncaam_torvik_weight_study import eval_weight,snapshot


def game(year, day=10, hour=1):
    return Game("123",year,datetime(2026,12,day,hour,tzinfo=timezone.utc),"Home","Away",False,(72,70),"1","2")


VAL=(112.,97.,70.,.9)

class TorvikWeightStudyTest(unittest.TestCase):
    def test_current_uses_tip_central_date(self):
        ratings={("20261209","home"):VAL,("20261209","away"):VAL,
                 ("20261208","home"):VAL,("20261208","away"):VAL}
        self.assertEqual(snapshot(game(2027),ratings)[0],"20261208")

    def test_midnight_uses_available_pretip_day(self):
        g=game(2027,hour=6)  # Midnight Central; immediately pretip still Dec 9.
        ratings={("20261209","home"):VAL,("20261209","away"):VAL,
                 ("20261208","home"):VAL,("20261208","away"):VAL}
        self.assertEqual(snapshot(g,ratings)[0],"20261208")

    def test_date_only_no_same_day_and_reject_wrong_team(self):
        ratings={("20261210","home"):VAL,("20261210","away"):VAL,
                 ("20261209","home"):VAL,("20261208","away"):VAL,("20261208","home"):VAL}
        self.assertEqual(snapshot(game(2026),ratings)[0],"20261208")
        del ratings["20261208","away"]
        self.assertIsNone(snapshot(game(2026),ratings))

    def test_evaluation_does_not_replace_missing_ratings(self):
        g=game(2027)
        fallback=(g,(2,142),None)
        self.assertEqual(eval_weight([fallback],0),eval_weight([fallback],1))
        two=[fallback,(g,(-6,132),(8,144))]
        self.assertEqual(eval_weight(two,0)["policy_winners"],1)
        self.assertEqual(eval_weight(two,.8)["policy_winners"],2)

if __name__=="__main__":
    unittest.main()
