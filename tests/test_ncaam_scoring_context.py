import unittest
from datetime import datetime, timedelta, timezone
from college_basketball import project as mbb
from college_basketball import scoring_context as sc
from college import simulate as sim
from copy import deepcopy
from random import Random
from unittest.mock import patch

T=datetime(2026,12,16,tzinfo=timezone.utc)
PROFILE=(70,1.1,1.0,.51,.34,.35,.72,.3,.29,.18)
def game(gid,date,home='1',away='2',season=2027,score=(80,70)):
    return mbb.Game(gid,season,date,home,away,False,score,home,away)

class ContextTest(unittest.TestCase):
    def test_prior_only_and_season_cold_start(self):
        games=[game(str(i),T-timedelta(days=10-i)) for i in range(4)]
        games.extend([game('same_day',T-timedelta(hours=2)),game('target',T),game('next_season',T+timedelta(days=1),season=2028)])
        obs={g.id:{g.home_id:PROFILE,g.away_id:PROFILE} for g in games}
        v=dict((g.id,x) for g,x in sc.basketball_features(games,obs,T+timedelta(days=2),mbb.GUARD))
        self.assertEqual(len(v['target']),sc.WIDTH);self.assertIsNone(v['next_season'])
        for k in ['same_day','target','next_season']:obs[k]['1']=tuple(999.0 for _ in PROFILE)
        w=dict((g.id,x) for g,x in sc.basketball_features(games,obs,T+timedelta(days=2),mbb.GUARD))
        self.assertEqual(v['target'],w['target'])
    def test_absent_profiles_no_new_prediction(self):
        gs=[game(str(i),T-timedelta(days=2-i)) for i in range(2)]
        rows=[(g,[1.],(1.,140.)) for g in gs]
        aug,ctx=sc.augment(rows,{},T,mbb.GUARD)
        self.assertEqual([x[-1] for g,x,p in aug],[0,0]);self.assertTrue(all(v is None for v in ctx.values()))
    def test_total_estimator_same_as_existing_fit(self):
        rows=[(game(str(i),T,season=2025+(i%2),score=(60+i%27,55+i%25)),[float(i%12),float(i%17)],(0.,140.)) for i in range(250)]
        base=mbb.fit(rows);a=mbb.predict(base,rows[:5]);candidate=sc.fit_total(rows,mbb.HALF_LIFE);b=sc.predict_total(candidate,rows[:5])
        self.assertEqual([p[1] for p in a],b)

class SimulationTest(unittest.TestCase):
    def test_margin_and_winner_preservation(self):
        errors=[(-4.3,-14.3),(1.0,6.0),(0.0,0.0),(8.3,-3.7)]
        calibration={'error_season':2025,'models':{m:{'groups':[errors]*4,'pooled':errors} for m in ('regular','ml')}}
        r={'id':'test','kickoff':T.isoformat(),'lines':{'home_spread':-3.5,'total':141.5},'regular':{'home_margin':2.5,'total':139},'ml':{'home_margin':3.4,'total':140.2}}
        a=sim.simulate(r,calibration,'NCAAM')
        changed=deepcopy(r);changed['ml']['total']=143.6;changed['ml_variant']='scoring_context_total_v1';changed['ml_simulation_reference_total']=140.2
        b=sim.simulate(changed,calibration,'NCAAM')
        self.assertEqual(b,sim.simulate(changed,calibration,'NCAAM'));self.assertEqual(a['models']['regular'],b['models']['regular'])
        for k in ('winner','spread','margin_range'):self.assertEqual(a['models']['ml'][k],b['models']['ml'][k])
        self.assertGreater(b['models']['ml']['total']['over'],a['models']['ml']['total']['over'])
        self.assertEqual(sum(b['models']['ml']['total'].values()),10000)
        self.assertEqual(sim.simulate(r,calibration,'FBS')['models']['ml'],sim.simulate({**r,'ml_variant':'scoring_context_total_v1','ml_simulation_reference_total':100},calibration,'FBS')['models']['ml'])
    def test_floor_and_stochastic_mean(self):
        src=[(1,8),(9,0),(12,14)]
        s=sim.shift_score_total(src,150,125,Random(123))
        self.assertEqual([h-a for h,a in src],[h-a for h,a in s]);self.assertTrue(all(min(pair)>=0 for pair in s))
        arr=sim.shift_score_total([(70,70)]*10000,140,141,Random(123))
        self.assertAlmostEqual(sum(sum(x) for x in arr)/10000,141,delta=.04)

if __name__=='__main__':unittest.main()
