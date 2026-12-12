import unittest

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml_metric_weights import GROUPS, designs, predictor
from regular_epa_weights import components, pred


class MetricWeightsTest(unittest.TestCase):
    def test_all_columns_receive_a_declared_test(self):
        self.assertEqual(sorted(i for group in GROUPS.values() for i in group),list(range(25)))
        self.assertEqual(len(list(designs())),43)

    def test_equal_penalty_matches_sklearn_and_scaling_changes_predictions(self):
        rng=np.random.default_rng(20)
        x=rng.normal(size=(120,4)); test=rng.normal(size=(15,4))
        y=rng.normal(size=(120,2))
        weights=[("equal",np.ones(4)),("changed",np.array([2,.5,0,1]))]
        p=dict(predictor(x,y,test,weights))
        ref=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(x,y).predict(test)
        np.testing.assert_allclose(p["equal"],ref,atol=1.e-10)
        scaler=StandardScaler().fit(x)
        v=weights[1][1]
        ref2=Ridge(alpha=100).fit(scaler.transform(x)*v,y).predict(scaler.transform(test)*v)
        np.testing.assert_allclose(p["changed"],ref2,atol=1.e-10)

    def test_regular_never_uses_target_week_epa(self):
        def fixture(w):
            return {"game_id":str(w),"home_team":"A","away_team":"B"}
        weeks={(2026,w):[fixture(w)] for w in range(1,6)}
        epa={(str(w),t):(s,.05) for w in range(1,6) for t,s in [("A",.1),("B",-.1)]}
        p=list(components(weeks,epa,(4.,4.,.5)))
        epa[("4","A")]=(10.,10.)
        changed=list(components(weeks,epa,(4.,4.,.5)))
        self.assertEqual(p[0],changed[0])
        self.assertNotEqual(p[1],changed[1])
        self.assertEqual(pred((0.,0.),(1.,1.),0),1.5)
