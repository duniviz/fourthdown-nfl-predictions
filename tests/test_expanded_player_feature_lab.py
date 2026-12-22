import unittest
from research.expanded_player_feature_lab import qb_workload,complete_lag,assess,DIMS,CORE

class ExpandedProps(unittest.TestCase):
    def test_qb_workload_and_missing(self):
        a={"season":2026,"week":4,"game_id":"g","team":"A","player_id":"qb","attempts":30,"passing_epa":9,"passing_20":3}
        b={**a,"player_id":"qb2","attempts":10,"passing_epa":-1,"passing_20":1}
        q=qb_workload({"weekly_2026":[a,b]})
        self.assertEqual(q["qb_workload","qb"],[((2026,4),[.75,.3,.1])])
        self.assertEqual(q["qb_workload","qb2"],[((2026,4),[.25,-.1,.1])])
        self.assertFalse(qb_workload({"weekly_2026":[a,a,b]}))
        self.assertFalse(qb_workload({"weekly_2026":[{**a,"passing_epa":None}]}))
    def test_future_and_partial_missing(self):
        s={("x","p"):[((2026,3),[1.,2.,3.]),((2026,4),[None,2.,3.]),((2026,5),[99.,99.,99.])]}
        self.assertEqual(complete_lag(s,"x","p",(2026,5),3),[1.,2.,3.,1.])
        self.assertEqual(complete_lag(s,"x","p",(2026,3),3),[0.,0.,0.,0.])
    def test_paired_replay(self):
        rows=[]
        for w in range(1,15):
            for i in range(8):
                r={"key":[2026,w],"market":"passing_yards","player_id":str(i),"team":"A","opponent":"B",
                   "base":[float(i+10)]*8,"actual":float(i+12),"baseline":float(i+10)}
                r.update({g:[1.] * DIMS[g] for g in CORE})
                rows.append(r)
        report=assess(rows,min_train=10,min_test=8)
        self.assertFalse(report["production_changed"])
        core=report["markets"]["passing_yards"]["variants"]["expanded_core"]
        self.assertEqual(core["confirmation"]["rows"],32)
        self.assertEqual(report["markets"]["passing_yards"]["variants"]["expanded_with_ftn"]["status"],"insufficient_matched_rows")
if __name__=="__main__":unittest.main()
