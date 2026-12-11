from datetime import datetime, timedelta, timezone
import unittest
from college_basketball.project import Game
from tools.ncaam_shot_profile_study import load_shots, style_rows, team_style

T=datetime(2025,2,1,18,tzinfo=timezone.utc)

def game(i,t):
    return Game(str(i),2025,t,"Duke","Virginia",False,(75,70),"h","a")

class ShotProfileTests(unittest.TestCase):
    def test_shrinks_own_and_allowed_independently(self):
        h=team_style([((60,35,13),(65,18,6))]*4)
        self.assertGreater(h[0],h[2])
        self.assertGreater(h[0],.36)
        self.assertLess(h[0],35/60)

    def test_excludes_recent_and_future_observations(self):
        target=game(0,T)
        prev=[game(i,T-timedelta(days=i)) for i in range(1,5)]
        same=game(5,T-timedelta(hours=3));future=game(6,T+timedelta(days=1))
        others={g.id:{"h":(60,30,12),"a":(60,20,5)} for g in prev}
        noisy={**others,same.id:{"h":(60,45,30),"a":(60,5,0)},future.id:{"h":(60,45,30),"a":(60,5,0)}}
        def row(games,data):return next(x for g,x in style_rows(games,data,T+timedelta(days=2)) if g.id==target.id)
        self.assertEqual(row(prev+[target],others),row(prev+[target,same,future],noisy))
        self.assertIsNone(row(prev[:3]+[target],others))

    def test_drops_conflicting_boxes(self):
        hdr="Season,DayNum,WTeamID,LTeamID,WFGA,WFGA3,WFGM3,LFGA,LFGA3,LFGM3\n"
        a="2025,75,115,123,60,25,10,59,22,8\n"
        b="2025,75,115,123,60,25,12,59,22,8\n"
        self.assertEqual({},load_shots(hdr+a+b))
        self.assertIn("2025-75-115-123",load_shots(hdr+a))

if __name__=="__main__":unittest.main()
