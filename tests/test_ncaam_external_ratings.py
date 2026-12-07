import io
from datetime import datetime, timezone
import unittest
from zipfile import ZipFile
from college_basketball.project import Game
from tools.ncaam_external_ratings import rating_projection, read_bundle, snapshot_for


def pack(csv):
    raw=io.BytesIO()
    with ZipFile(raw,"w") as z:z.writestr("2025_team_results_daily.csv",csv)
    return raw.getvalue()


class TRankStudy(unittest.TestCase):
    def test_joins_previous_day_only_and_ignores_final_columns(self):
        game=Game("game",2025,datetime(2025,1,10,tzinfo=timezone.utc),"Duke","North Carolina",True,(90,80))
        data=pack("date,team,adjoe,adjde,adjt,barthag,AdjOEFinal\n"
                  "20250109,Duke,115,93,68,.9,130\n"
                  "20250109,North Carolina,110,100,72,.7,110\n"
                  "20250110,Duke,140,91,68,.9,140\n")
        ratings=read_bundle(data)
        home,away=snapshot_for(game,ratings)
        self.assertEqual((115,93,68,.9),home)
        self.assertEqual((110,100,72,.7),away)
        self.assertIsNone(snapshot_for(game,{("20250110","duke"):home,("20250110","northcarolina"):away}))

    def test_conflicting_same_day_ratings_fail_closed(self):
        data=pack("date,team,adjoe,adjde,adjt,barthag\n"
                  "20250109,Duke,115,93,68,.9\n20250109,Duke,112,91,68,.9\n")
        self.assertNotIn(("20250109","duke"),read_bundle(data))

    def test_neutral_removes_home_adjustment(self):
        a,b=(110,95,68,.7),(106,97,67,.6)
        h, ht=rating_projection(a,b,False)
        n, nt=rating_projection(a,b,True)
        self.assertAlmostEqual(h-n,3.3)
        self.assertEqual(ht,nt)


if __name__=="__main__":unittest.main()
