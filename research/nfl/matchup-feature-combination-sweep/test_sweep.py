import unittest
from sweep import subset,criteria,tag,GROUPS,VARIANTS
class SweepTests(unittest.TestCase):
    def test_exhaustive_unique_subsets(self):
        sets={tuple(subset(m)) for m in range(128)}
        self.assertEqual(len(sets),128)
        self.assertEqual(subset(0),[0,1,2,3])
        self.assertEqual(subset(31),list(range(34)))
        self.assertEqual(subset(127),list(range(54)))
        self.assertEqual(VARIANTS,640)
    def test_selection_separates_hits_and_probability(self):
        a={'winner_hits':12,'brier':.20,'ats_hits':8,'margin_mae':10,'ou_hits':6,'total_mae':8}
        b={'winner_hits':11,'brier':.19,'ats_hits':9,'margin_mae':11,'ou_hits':7,'total_mae':9}
        self.assertLess(criteria('winner_hits',a),criteria('winner_hits',b))
        self.assertLess(criteria('brier',b),criteria('brier',a))
        self.assertLess(criteria('ats_hits',b),criteria('ats_hits',a))
        self.assertLess(criteria('ou_hits',b),criteria('ou_hits',a))
if __name__=='__main__':unittest.main()
