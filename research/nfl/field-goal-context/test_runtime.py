import unittest,copy
from runtime import candidate_residual
from pathlib import Path
import json
class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.a=json.loads(Path(__file__).with_name('example-artifact.json').read_text())
        r=self.a['games'][0]; self.g={k:r[k] for k in ['game_id','home','away','kickoff_utc','season','week']};self.g['is_locked']=False
        self.now=self.a['generated_at_utc']
    def test_prospective_game_and_no_current_kicker_fabrication(self):
        z=candidate_residual(self.a,self.g,self.now);self.assertTrue(z['eligible'],z);self.assertNotEqual(z['delta'],None)
        self.assertFalse(candidate_residual(self.a,self.g,self.now,'recent_kicker')['eligible'])
    def test_locked_wrong_game_or_after_kickoff_fails_closed(self):
        for change in [{'is_locked':True},{'home':'OTHER'},{'week':99},{'kickoff_utc':'2099-01-01T00:00:00Z'}]:
            self.assertFalse(candidate_residual(self.a,{**self.g,**change},self.now)['eligible'])
        self.assertFalse(candidate_residual(self.a,self.g,self.g['kickoff_utc'])['eligible'])
    def test_incomplete_or_duplicate_artifact_fails_closed(self):
        a=copy.deepcopy(self.a);a['previous_week_complete']=False
        self.assertFalse(candidate_residual(a,self.g,self.now)['eligible'])
        a=copy.deepcopy(self.a);a['games'].append(a['games'][0])
        self.assertFalse(candidate_residual(a,self.g,self.now)['eligible'])
        a=copy.deepcopy(self.a);a['models']['opportunity']['scale'][0]=0
        self.assertFalse(candidate_residual(a,self.g,self.now)['eligible'])
    def test_kicker_receipts_exact_identity_and_pregame(self):
        r=self.a['games'][0]
        receipts={side:dict(verified=True,source='official_starter_receipt',game_id=r['game_id'],team=r[side],gsis_id=r['prior_kicker'][side],captured_at_utc=self.now,kickoff_utc=r['kickoff_utc']) for side in ['home','away']}
        self.assertTrue(candidate_residual(self.a,self.g,self.now,'recent_kicker',receipts)['eligible'])
        receipts['away']['gsis_id']='wrong'
        self.assertFalse(candidate_residual(self.a,self.g,self.now,'recent_kicker',receipts)['eligible'])
if __name__=='__main__':unittest.main()
