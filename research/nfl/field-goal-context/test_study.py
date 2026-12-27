import unittest
import numpy as np
import pandas as pd
from study import bucket,build,metric
class TestStudy(unittest.TestCase):
    def test_distance_bins(self):
        self.assertEqual([bucket(x) for x in [39,40,49,50,54,55]],[0,1,1,2,2,3])
    def test_same_week_does_not_enter_candidate_features(self):
        games=[{"game_id":str(w),"season":2025,"week":w,"home_team":"BUF","away_team":"NYJ","home_score":25,"away_score":20,"total_line":42.5,"roof":"dome","div_game":1,"home_rest":7,"away_rest":7} for w in range(1,6)]
        s=pd.DataFrame(games)
        x=np.array([11,63,.1,5.5,1,2,3,1,3])
        data={(str(w),t):(x.copy(),[(1,1,"k-"+t),(2,0,"k-"+t)]) for w in range(1,6) for t in ["BUF","NYJ"]}
        before,_=build(s,data)
        data["4","BUF"]=(x*3,[(3,1,"other")]);after,_=build(s,data)
        for k in ["base","opportunity","range","kicker","recent_range","recent_kicker"]:
            self.assertEqual(before.loc[before.id=="4",k+"_h"].iloc[0],after.loc[after.id=="4",k+"_h"].iloc[0])
        self.assertNotEqual(before.loc[before.id=="5","kicker_h"].iloc[0],after.loc[after.id=="5","kicker_h"].iloc[0])
    def test_grading_separates_push_and_no_pick(self):
        r=metric([45,40,42.5],[45,40,45],[42.5,40,42.5]);self.assertEqual((r["hits"],r["misses"],r["push"],r["no_pick"]),(1,0,1,1))
if __name__=="__main__":unittest.main()
