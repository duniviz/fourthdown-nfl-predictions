import copy,unittest
from datetime import datetime,timedelta,timezone
from live.regular_rush_drive import apply,delta,load_weights,eligible
from scripts.capture_pregame_snapshots import capture

NOW=datetime(2026,12,29,15,tzinfo=timezone.utc)
KICK=NOW+timedelta(hours=3)
GID='2026_17_BAL_CIN'
def fixture():
    forecast={'season':2026,'week':17,'generated_at_utc':(NOW-timedelta(minutes=10)).isoformat(),'games':[{'game_id':GID,'season':2026,'week':17,'home':'CIN','away':'BAL','kickoff_utc':KICK.isoformat()}]}
    feed={'season':2026,'week':17,'generated_at_utc':(NOW-timedelta(minutes=5)).isoformat(),'players':[{'game_id':GID,'player_id':'p','team':'BAL','opponent':'CIN','player':'Example','stat_key':'rushing_yards','market_key':'player_rushing_yards','projection':35.,'player_ml_shadow':{'active':False,'candidate':38.}}]}
    w,d=load_weights();v=w['mean'][:];i=max(range(len(v)),key=lambda i:abs(w['coef'][i]));v[i]+=5*w['scale'][i]*(1 if w['coef'][i]>0 else -1)
    profile={'delta':delta(w,v,35.),'prior_yards':35.,'features':v,'last_three_team_games':{'BAL':['a','b','c'],'CIN':['d','e','f']}}
    return forecast,feed,w,d,{(GID,'p'):profile}
class RushingDriveTests(unittest.TestCase):
    def test_only_regular_changed(self):
        f,p,w,d,proof=fixture();before=copy.deepcopy(p)
        p['players'].append(dict(p['players'][0],stat_key='receiving_yards'))
        self.assertEqual(apply(p,f,[],proof,w,d,NOW),1)
        row=p['players'][0];self.assertGreater(row['projection'],35);self.assertLessEqual(row['projection'],41)
        self.assertEqual(row['player_ml_shadow'],before['players'][0]['player_ml_shadow'])
        self.assertEqual(p['players'][1]['projection'],35.)
        self.assertEqual(apply(p,f,[],proof,w,d,NOW),0)
    def test_gate_and_bad_proof(self):
        for variant in ('locked','late','active','wrong_team','tampered','duplicate'):
            f,p,w,d,proof=fixture();locks=[];now=NOW
            if variant=='locked':locks=[{'game_id':GID,'lock_status':'official'}]
            if variant=='late':now=KICK-timedelta(minutes=20)
            if variant=='active':p['players'][0]['player_ml_shadow']['active']=True
            if variant=='wrong_team':p['players'][0]['team']='NYG'
            if variant=='tampered':proof[(GID,'p')]['delta']=100.
            if variant=='duplicate':p['players'].append(copy.deepcopy(p['players'][0]))
            self.assertEqual(apply(p,f,locks,proof,w,d,now),0,variant)
    def test_history_proof_preserved(self):
        f,p,w,d,proof=fixture();self.assertEqual(apply(p,f,[],proof,w,d,NOW),1)
        row={**p['players'][0],'generated_at_utc':p['generated_at_utc']}
        saved=capture([], [row], [], {GID:KICK}, NOW)
        self.assertEqual(saved[0]['regular_rush_drive_context'],row['regular_rush_drive_context'])
        self.assertEqual(capture(saved,[row],[],{GID:KICK},KICK),saved)
        bad={**row,'regular_rush_drive_context':{**row['regular_rush_drive_context'],'adjusted_projection':999}}
        self.assertNotIn('regular_rush_drive_context',capture([],[bad],[],{GID:KICK},NOW)[0])
if __name__=='__main__':unittest.main()
