import copy
import unittest
import pandas as pd
from study import BASE, COMP, features, qb_value, qb_power_update

class PowerStudyTests(unittest.TestCase):
    def test_qb_prior_shrinks_and_caps(self):
        self.assertEqual(qb_value({},'rookie'),0)
        self.assertLess(qb_value({'qb':(5,5)},'qb'),2)
        self.assertEqual(qb_value({'qb':(1000,1000)},'qb'),7)
        self.assertEqual(qb_value({'qb':(1000,-1000)},'qb'),-7)
    def test_rating_update_is_zero_sum_and_qb_context_changes_update(self):
        h,a=qb_power_update(3,-2,10,0,0,1.7)
        self.assertAlmostEqual(h+a,1)
        hq,aq=qb_power_update(3,-2,10,5,0,1.7)
        self.assertLess(hq,h)
        self.assertAlmostEqual(hq+aq,1)
    def test_target_week_stats_and_actual_qb_not_features(self):
        games=[];obs={}
        for w in range(1,6):
            gid=f'2026_{w:02}_NYG_DET'
            games.append(dict(game_id=gid,season=2026,week=w,home_team='DET',away_team='NYG',home_score=24,away_score=20,location='Home',div_game=0,home_rest=7,away_rest=7,gameday=f'2026-09-{w+7:02}',gametime='13:00',spread_line=3.,total_line=44.5))
            for t in ('DET','NYG'):
                obs[gid,t]={**{k:1. for k in BASE},**{'comp_'+k:1. for k in COMP},'primary':t+'qb','qb_rows':{t+'qb':(30,5.)}}
        original=features(pd.DataFrame(games),obs)
        modified=copy.deepcopy(obs);g='2026_04_NYG_DET'
        modified[g,'DET'].update(primary='otherqb',qb_rows={'otherqb':(50,-10.)},epa=100.,comp_epa=100.)
        after=features(pd.DataFrame(games),modified)
        self.assertEqual(original[0],after[0])
        self.assertNotEqual(original[1]['both'],after[1]['both'])
if __name__=='__main__':unittest.main()
