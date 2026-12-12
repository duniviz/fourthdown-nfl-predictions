import unittest
import numpy as np
from types import SimpleNamespace
import fbs_feature_weights as s
class WeightTest(unittest.TestCase):
    def test_weights_scale_after_standardization_not_missing_flags(self):
        changed=s.feature_scale(39,{'advanced':.25,'pace':4})
        self.assertEqual(changed[12],.5)
        self.assertEqual(changed[25],1)
        self.assertEqual(changed[26],2)
        self.assertEqual(changed[38],1)
        np.testing.assert_equal(s.feature_scale(26,{'pace':4}),np.ones(26))
    def test_bad_width_fails_closed(self):
        with self.assertRaises(ValueError):s.feature_scale(27,{})
    def test_regular_keeps_total_and_home_edge(self):
        v=[30,27,24,22,5,5,7,7,40,0,0,0]; old=(0,55)
        delta=s.regular(SimpleNamespace(neutral=False),v,old,.90)
        neutral=s.regular(SimpleNamespace(neutral=True),v,old,.90)
        self.assertAlmostEqual(delta['home_margin']-neutral['home_margin'],2.4)
        self.assertEqual(delta['total'],55)
    def test_selection_ignores_non_development_year(self):
        def stat(w,m=1,t=1):return {'dev_winner_count':w,'games':1,'mae_margin':[1,m],'mae_total':[1,t]}
        x={2023:{'ml':{'live':stat(5),'feature':stat(6,t=2)}},
           2024:{'ml':{'live':stat(5),'feature':stat(6,t=2)}},
           2026:{'ml':{'live':stat(1000),'feature':stat(0,t=0)}}}
        self.assertEqual(s.select(x,'ml','margin'),'feature')
        self.assertEqual(s.select(x,'ml','total'),'live')
