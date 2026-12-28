import copy,sys,unittest
from pathlib import Path
import pandas as pd
# Import this file under its own distinct module name; parent research study is also named study.py.
import importlib.util
spec=importlib.util.spec_from_file_location('advanced_signals',Path(__file__).with_name('study.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class AdvancedSignalsTests(unittest.TestCase):
    def test_pooled_rate_not_mean_of_rates(self):
        self.assertAlmostEqual(m.mean_ratio([(1,1),(0,9)]),.1)
        self.assertIsNone(m.mean_ratio([(0,0),(1,1)],5))
    def test_prior_week_only(self):
        schedule=pd.DataFrame([dict(game_id=f'g{w}',season=2026,week=w,home_team='DET',away_team='NYG') for w in range(1,6)])
        base=[dict(game_id=f'g{w}') for w in range(1,6)]
        stats={g:{(f'g{w}',t):{k:(1,2) for k in keys} for w in range(1,6) for t in ('DET','NYG')} for g,keys in m.GROUPS.items()}
        before=m.prior_groups(schedule,base,stats)
        new=copy.deepcopy(stats);new['pressure'][('g4','DET')]['press']=(2,2)
        after=m.prior_groups(schedule,base,new)
        self.assertEqual(before[3],after[3])
        self.assertNotEqual(before[4]['pressure'],after[4]['pressure'])
    def test_units(self):
        self.assertEqual(m.position('LT'),'ol')
        self.assertEqual(m.position('CB'),'secondary')
        self.assertEqual(m.position('DE'),'front')
        self.assertIsNone(m.position('QB'))
if __name__=='__main__':unittest.main()
