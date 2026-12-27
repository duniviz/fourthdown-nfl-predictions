import unittest
from copy import deepcopy
import pandas as pd
from qbr_xpass_totals import rows_from,exact_archived,team,BASE_NAMES,XPASS_NAMES,QBR_NAMES

class PriorOnly(unittest.TestCase):
    def test_same_week_target_never_used(self):
        games=pd.DataFrame([{'game_id':f'c{i}','season':2026,'week':i,'home_team':'A','away_team':'B','home_score':21,'away_score':24,'gameday':f'2026-09-{i+1:02d}','gametime':'13:00','total_line':44.5} for i in range(1,6)])
        profile={k:1. for k in BASE_NAMES+XPASS_NAMES+QBR_NAMES}
        features={(f'c{i}',t):dict(profile) for i in range(1,6) for t in ('A','B')}
        orig=next(r for r in rows_from(games,features) if r['game_id']=='c4')
        features['c4','A']={k:999. for k in profile}
        features['c5','B']={k:999. for k in profile}
        new=next(r for r in rows_from(games,features) if r['game_id']=='c4')
        self.assertEqual(orig,new)
    def test_fewer_than_three_qualified_rows_is_unavailable(self):
        games=pd.DataFrame([{'game_id':f'c{i}','season':2026,'week':i,'home_team':'A','away_team':'B','home_score':21,'away_score':24,'gameday':f'2026-09-{i+1:02d}','gametime':'13:00','total_line':44.5} for i in range(1,5)])
        profile={k:1. for k in BASE_NAMES+XPASS_NAMES+QBR_NAMES};features={(f'c{i}',t):dict(profile) for i in range(1,5) for t in ('A','B')}
        del features['c2','A']['qbr_total']
        self.assertEqual(rows_from(games,features),[])
    def test_verified_raid_alias(self):
        self.assertEqual(team('OAK'),team('LV'));self.assertEqual(team('LAR'),team('LA'))

class Archive(unittest.TestCase):
    def test_regular_survives_missing_ml_and_late_quotes_excluded(self):
        starts='2026-12-10T18:00:00+00:00';capture='2026-12-10T17:30:00+00:00';forecast='2026-12-10T15:30:00+00:00';quote='2026-12-10T17:25:00+00:00'
        row={'game_id':'x','kickoff':starts,'actual_home':21.,'actual_away':24.,'actual_total':45.,'home':'A','away':'B'}
        lock={'game_id':'x','home':'A','away':'B','season':2026,'week':13,'kickoff_utc':starts,'captured_at_utc':capture,'forecast_at_utc':forecast,'dk_at_utc':quote,'dk_total_observed_at_utc':quote,'dk_total_updated_at_utc':quote,'source':'DraftKings','lock_status':'official','dk_total':44.5,'projected_total':46.}
        final={**lock,'home_score':21.,'away_score':24.}
        self.assertEqual(exact_archived({'x':row},[lock],[final]),[{'game_id':'x','line':44.5,'actual':45.,'regular':46.,'ml':None}])
        wrong=deepcopy(lock);wrong['dk_total_updated_at_utc']=starts
        self.assertEqual(exact_archived({'x':row},[wrong],[final]),[])
if __name__=='__main__':unittest.main()
