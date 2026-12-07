import unittest
from datetime import datetime,timezone
from college_basketball import project as p

UTC=timezone.utc
NOW=datetime(2026,12,7,2,tzinfo=UTC)
GAME=p.Game("g",2027,datetime(2026,12,8,0,tzinfo=UTC),"Iowa","Indiana",False,None)

class LiveTRank(unittest.TestCase):
    def test_blends_only_when_both_teams_have_a_prior_snapshot(self):
        ratings={("20261205","iowa"):(110,91,68,.9),
                 ("20261205","indiana"):(102,97,70,.72)}
        v,meta=p.regular_forecast(GAME,(4,140),((8,144),.25),ratings,["20261205"],NOW)
        self.assertEqual(p.REGULAR_TRANK,meta["source"])
        self.assertEqual("20261205",meta["ratings_date"])
        self.assertNotEqual((4,140),v)
        del ratings[("20261205","iowa")]
        self.assertEqual(((4,140),{"source":p.REGULAR_BASELINE}),
                         p.regular_forecast(GAME,(4,140),((8,144),.25),ratings,["20261205"],NOW))

    def test_does_not_use_same_day_future_or_stale_dates(self):
        bad=["20261203","20261206","20261207"]
        r={(d,t):(110,91,68,.9) for d in bad for t in ("iowa","indiana")}
        self.assertEqual(p.REGULAR_BASELINE,p.regular_forecast(GAME,(4,140),((8,144),.25),r,bad,NOW)[1]["source"])

    def test_started_game_never_receives_this_blend(self):
        self.assertEqual(p.REGULAR_BASELINE,p.regular_forecast(GAME,(4,140),((8,144),.25),{},[],GAME.date)[1]["source"])

if __name__=="__main__":unittest.main()
