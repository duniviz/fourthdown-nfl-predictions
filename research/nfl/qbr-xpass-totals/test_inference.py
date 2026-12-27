import unittest
from copy import deepcopy
from inference import build_profiles,context,predict_delta,SCHEMA,BASE_NAMES,QBR_NAMES

def game(i,score=(21,24)):
    return {'game_id':f'g{i}','season':2026,'week':i,'game_type':'REG','home_team':'A','away_team':'B','home_score':score[0],'away_score':score[1],'espn':str(100+i)}
def evidence(s):
    pbp=[];qbr=[]
    for t,o,pid in [('A','B','00-1'),('B','A','00-2')]:
        for typ in ('pass','run'):
            pbp.append({'game_id':s['game_id'],'posteam':t,'defteam':o,'play_type':typ,'epa':.2,'success':1,'cpoe':2.,'yardline_100':10,'passer_player_id':pid,'rusher_player_id':pid,'total_home_score':s['home_score'],'total_away_score':s['away_score']})
        qbr.append({'nflverse_game_id':s['game_id'],'game_id':s['espn'],'season':2026,'season_type':'Regular','week_num':s['week'],'team_abb':t,'opp_abb':o,'gsis_id':pid,'qualified':True,'qb_plays':25,'qbr_total':65,'qbr_raw':60,'pts_added':3})
    return pbp,qbr

class InferenceTests(unittest.TestCase):
    def test_all_target_week_data_excluded(self):
        gs=[game(i) for i in range(1,5)];pb=[];qb=[]
        for s in gs:
            p,q=evidence(s);pb+=p;qb+=q
        rows=build_profiles(gs,pb,qb,2026,4)
        self.assertNotIn(('g4','A'),rows);v,e=context(gs[-1],gs,rows)
        self.assertEqual(len(v),45);self.assertEqual(e['A']['latest_game_id'],'g3')
    def test_nonqualified_or_missing_latest_is_fail_closed(self):
        gs=[game(i) for i in range(1,6)];pb=[];qb=[]
        for s in gs:
            p,q=evidence(s);pb+=p;qb+=q
        for q in qb:
            if q['nflverse_game_id']=='g4' and q['team_abb']=='A':q['qualified']=False
        rows=build_profiles(gs,pb,qb,2026,5)
        self.assertIsNone(rows['g4','A'].get('qbr_total'))
        self.assertEqual(context(gs[-1],gs,rows),(None,'latest_completed_source_missing'))
    def test_duplicate_qbr_and_score_mismatch_removed(self):
        gs=[game(1),game(2)];pb=[];qb=[]
        for s in gs:
            p,q=evidence(s);pb+=p;qb+=q
        qb.append({**qb[0],'qbr_total':95})
        for p in pb:
            if p['game_id']=='g2':p['total_home_score']=10
        rows=build_profiles(gs,pb,qb,2026,3)
        self.assertIsNone(rows['g1','A'].get('qbr_total'));self.assertNotIn(('g2','A'),rows)
    def test_artifact_fail_closed_and_delta(self):
        a={'schema':SCHEMA,'target_season':2026,'models':{'base':{'mean':[0.]*27,'scale':[1.]*27,'coefs':[0.]*27,'intercept':44.},'qbr':{'mean':[0.]*45,'scale':[1.]*45,'coefs':[0.]*44+[2.],'intercept':40.}}}
        self.assertEqual(predict_delta(a,[0.]*44+[3.],2026),{'base':44.,'qbr':46.,'delta':2.})
        self.assertIsNone(predict_delta(a,[0.]*45,2027));self.assertIsNone(predict_delta(a,[0.]*44+[None],2026))
if __name__=='__main__':unittest.main()
