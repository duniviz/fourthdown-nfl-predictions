import json, tempfile, unittest
from pathlib import Path
import numpy as np
import pandas as pd
from tools.nfl_shared_play_volume_study import avg,replay
class TestStudy(unittest.TestCase):
    def test_prior_average(self):
        h=[(2025,[10,20]),(2026,[30,40])]
        got=avg(h,2026,[0,0]);self.assertTrue(np.allclose(got,(np.array([10,20])*.425+np.array([30,40]))/1.425))
    def test_match_locked_actual_and_ambiguous_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); weekly=root/'weekly.json';players=root/'players.csv'
            players.write_text('gsis_id,display_name\np1,Player A\np2,Player B\np3,Player B\n')
            d=dict(game_id='g',label='Player A',actual=10,regular=4,ml=5,dk_line=4.5,evidence_source='official_lock')
            weekly.write_text(json.dumps({'weeks':[{'season':2026,'markets':[{'market':'rushing_yards','details':[d,{**d,'label':'Player B'},{**d,'actual':11},{**d,'evidence_source':'recovered'}]}]}]}))
            p=pd.DataFrame([{'game_id':'g','year':2026,'pid':'p1','market':'rushing_yards','actual':10,'multiplier':1.3}])
            r=replay(p,{'players':{'rushing_yards':{'blend':1}}},weekly,players)
            self.assertEqual(r['excluded'],{'ambiguous_name':1,'actual_mismatch':1})
            self.assertEqual(r['markets']['rushing_yards']['results']['regular']['hits'],0)
            self.assertEqual(r['markets']['rushing_yards']['results']['adjusted_regular']['hits'],1)
if __name__=='__main__':unittest.main()
