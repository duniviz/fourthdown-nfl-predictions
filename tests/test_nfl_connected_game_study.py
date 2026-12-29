"""Research-only conservation checks for the connected game scenario prototype."""
import unittest
import numpy as np
from tools.nfl_connected_game_study import allocations, constrained_tds, distribute_yards, player_scenarios, MARKETS

class ConnectedStudyTests(unittest.TestCase):
    def test_conserve_counts_yards_tds(self):
        rng=np.random.default_rng(42)
        counts=np.arange(10000)%35
        opp=allocations(counts,[5.,3.,1.],rng)
        self.assertTrue(np.array_equal(opp.sum(axis=1),counts))
        tds=constrained_tds(counts//5,opp,[.03,.02,.01],rng)
        self.assertTrue(np.all(tds<=opp))
        self.assertTrue(np.array_equal(tds.sum(axis=1),counts//5))
        yards=distribute_yards(counts*3.4,opp,[4.,3.,1.])
        self.assertTrue(np.allclose(yards.sum(axis=1),counts*3.4))
    def test_connected_passing_rushing_receiving_invariants(self):
        rng=np.random.default_rng(5)
        sample=np.tile([21,0,60,32,22,220,2,26,100,1,2],(10000,1)).astype(float)
        prior={'_clock':2026*18+9}
        for role in MARKETS:
            for name,vals in (('first',[25,17,180,1] if role=='passing' else [12,50,.3] if role=='rushing' else [7,4,50,.4]),
                              ('second',[2,1,12,.1] if role=='passing' else [9,30,.3] if role=='rushing' else [4,3,30,.2])):
                prior[('DET',name,role)]=[(2026,w,np.array(vals,float)) for w in range(4,9)]
        rows=player_scenarios('DET',sample,prior,2026,rng)
        self.assertIn(('first','passing_yards'),rows)
        self.assertIn(('second','receiving_tds'),rows)
        self.assertTrue(all(np.isfinite(x).all() for x in rows.values()))
    def test_missing_opportunity_keeps_explicit_other(self):
        rng=np.random.default_rng(10)
        opp=allocations(np.zeros(50,dtype=int),[1.,1.],rng)
        self.assertTrue(np.allclose(distribute_yards(np.ones(50),opp,[1.,1.])[:,-1],1.))
if __name__=='__main__':unittest.main()
