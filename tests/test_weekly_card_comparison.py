import unittest
from tools.weekly_card_comparison import build, pick_result, hit_summary

class WeeklyCardComparisonTests(unittest.TestCase):
    def test_recovery_requires_published_pre_game_matching_observation(self):
        obs={'game_id':self.gid,'kickoff_utc':self.kick,'forecast_at_utc':self.forecast,
             'captured_at_utc':self.saved,'projected_total':43.43,'dk_total':44.5,
             'dk_at_utc':'2026-11-20T00:52:00+00:00',
             'game_ml_shadow':{'markets':{'game_total':{'candidate':47.43}}}}
        self.lock['game_ml_shadow']={}
        recovered={**self.batch,'published_at_utc':'2026-11-20T00:01:00+00:00'}
        report=build([self.game],[self.lock],[],[],[],[recovered],[obs])
        row=report['weeks'][0]['markets'][0]['details'][0]
        self.assertEqual((row['evidence_source'],row['dk_line'],row['regular_pick_result']),('recovered_pregame_observation',44.5,'hit'))
        recovered['published_at_utc']='2026-11-20T01:00:00+00:00'
        self.assertEqual(build([self.game],[self.lock],[],[],[],[recovered],[obs])['weeks'],[])
        recovered['published_at_utc']='2026-11-20T00:01:00+00:00';obs['captured_at_utc']=self.kick
        self.assertEqual(build([self.game],[self.lock],[],[],[],[recovered],[obs])['weeks'],[])
    def test_embedded_card_survives_archive_rotation(self):
        evidence={**self.batch,'published_at_utc':'2026-11-20T00:01:00+00:00',
                  'selected':{'model':'ridge','samples':4}}
        self.lock.update(game_ml_card_evidence={'game_total':evidence},dk_total=44.5,
                         dk_at_utc='2026-11-20T00:52:00+00:00')
        report=build([self.game],[self.lock],[],[],[],[])
        self.assertEqual(report['weeks'][0]['markets'][0]['details'][0]['ml'],45)
        evidence['source_forecast_at_utc']='2026-11-19T23:45:00+00:00'
        self.assertEqual(build([self.game],[self.lock],[],[],[],[])['weeks'],[])
        evidence['source_forecast_at_utc']=self.forecast
        evidence['kickoff_utc']='2026-11-20T02:15:00+00:00'
        self.assertEqual(build([self.game],[self.lock],[],[],[],[])['weeks'],[])

    def test_official_match_without_quote_does_not_block_verified_backup(self):
        evidence={**self.batch,'published_at_utc':'2026-11-20T00:01:00+00:00'}
        obs={**self.lock,'game_ml_card_evidence':{'game_total':evidence},'dk_total':44.5,
             'dk_at_utc':'2026-11-20T00:52:00+00:00'}
        report=build([self.game],[self.lock],[],[],[],[self.batch],[obs])
        row=report['weeks'][0]['markets'][0]['details'][0]
        self.assertEqual((row['evidence_source'],row['dk_line']),('recovered_pregame_observation',44.5))
        obs['dk_total_observed_at_utc']='2026-11-20T00:54:00+00:00'
        report=build([self.game],[self.lock],[],[],[],[self.batch],[obs])
        row=report['weeks'][0]['markets'][0]['details'][0]
        self.assertEqual((row['evidence_source'],row['dk_line']),('official_lock',None))

    def test_pick_grading_push_no_pick_and_spread_direction(self):
        self.assertEqual(pick_result('game_margin_home',7,10,-3.5),'hit')
        self.assertEqual(pick_result('game_margin_home',2,10,-3.5),'miss')
        self.assertEqual(pick_result('game_total',47,44,44),'push')
        self.assertEqual(pick_result('game_total',44,47,44),'no_pick')
        self.assertEqual(pick_result('game_total',47,44,None),'unavailable')
        rows=[{'result':x} for x in ('hit','miss','push','no_pick','unavailable')]
        self.assertEqual(hit_summary(rows,'result'),{'hits':1,'misses':1,'pushes':1,'no_picks':1,'unavailable':1,'hit_pct':50.0})

    def test_line_must_be_observed_before_saved_lock(self):
        self.lock.update({'dk_total':44.5,'dk_at_utc':'2026-11-20T00:52:00+00:00'})
        market=build([self.game],[self.lock],[],[],[],[self.batch])['weeks'][0]['markets'][0]
        self.assertEqual(market['regular_hits']['hit_pct'],100.0)
        self.assertEqual(market['ml_hits']['hit_pct'],0.0)
        self.lock['dk_at_utc']='2026-11-20T00:54:00+00:00'
        market=build([self.game],[self.lock],[],[],[],[self.batch])['weeks'][0]['markets'][0]
        self.assertEqual(market['regular_hits']['unavailable'],1)
        self.assertIsNone(market['regular_hits']['hit_pct'])
    def setUp(self):
        self.gid='2026_11_IND_HOU'; self.kick='2026-11-20T01:15:00+00:00'
        self.forecast='2026-11-19T23:46:00+00:00'; self.saved='2026-11-20T00:53:00+00:00'
        self.game={'game_id':self.gid,'home_score':26,'away_score':3}
        self.lock={'game_id':self.gid,'away':'IND','home':'HOU','kickoff_utc':self.kick,'forecast_at_utc':self.forecast,'captured_at_utc':self.saved,'lock_status':'last_available','projected_margin_home':6.85,'projected_total':43.43,'game_ml_shadow':{'markets':{'game_margin_home':{'candidate':9.69},'game_total':{'candidate':47.43}}}}
        self.batch={'game_id':self.gid,'player_id':'GAME','market':'game_total','kickoff_utc':self.kick,'generated_at_utc':'2026-11-20T00:00:00+00:00','predictions':{'current':47.43,'ridge':45},'selected':None}

    def test_game_compares_frozen_card_estimates(self):
        d=build([self.game],[self.lock],[],[],[],[self.batch]); m=d['weeks'][0]['markets'][0]
        self.assertEqual((m['market'],m['winner'],m['samples']),('game_total','regular',1))
        self.assertEqual((m['details'][0]['actual'],m['regular_mae'],m['ml_mae']),(29,14.43,18.43))

    def test_selected_algorithm_and_missing_or_late_evidence(self):
        self.batch['selected']={'model':'ridge','samples':4}
        d=build([self.game],[self.lock],[],[],[],[self.batch]);self.assertEqual(d['weeks'][0]['markets'][0]['details'][0]['ml'],45)
        self.batch['generated_at_utc']=self.kick
        self.assertEqual(build([self.game],[self.lock],[],[],[],[self.batch])['weeks'],[])
        self.assertEqual(build([self.game],[self.lock],[],[],[],[])['weeks'],[])

    def test_saved_game_shadow_is_reported_separately_from_late_batch(self):
        self.batch['generated_at_utc']='2026-11-20T01:00:00+00:00'
        report=build([self.game],[self.lock],[],[],[],[self.batch])
        self.assertEqual(report['weeks'],[])
        group=next(m for m in report['game_shadow_comparisons'][0]['markets'] if m['market']=='game_total')
        self.assertEqual((group['samples'],group['regular_mae'],group['shadow_mae']),(1,14.43,18.43))
        self.lock['captured_at_utc']=self.kick
        self.assertEqual(build([self.game],[self.lock],[],[],[],[self.batch])['game_shadow_comparisons'],[])

    def test_older_saved_batch_survives_a_later_refresh(self):
        later={**self.batch,'generated_at_utc':'2026-11-20T01:00:00+00:00'}
        report=build([self.game],[self.lock],[],[],[],[later,self.batch])
        self.assertEqual(report['weeks'][0]['markets'][0]['ml_mae'],18.43)
        conflict={**self.batch,'selected':{'model':'ridge','samples':4}}
        self.assertEqual(build([self.game],[self.lock],[],[],[],[self.batch,conflict])['weeks'],[])
        recovered={**self.batch,'published_at_utc':'2026-11-20T00:54:00+00:00'}
        self.assertEqual(build([self.game],[self.lock],[],[],[],[recovered])['weeks'],[])
        recovered['published_at_utc']='2026-11-20T00:01:00+00:00'
        self.assertEqual(build([self.game],[self.lock],[],[],[],[recovered])['weeks'][0]['markets'][0]['samples'],1)

    def test_player_requires_matching_history_snapshot_and_same_actual(self):
        snap={'game_id':self.gid,'player_id':'p','player':'Player','market':'player_rush_yds','kickoff':self.kick,'captured_at':self.forecast,'saved_at_utc':self.saved,'projection':42}
        hist={'game_id':self.gid,'player_id':'p','position':'RB','stat_key':'rushing_yards','forecast_captured_at_utc':self.forecast,'saved_at_utc':self.saved,'projection':42,'player_ml_shadow':{'candidate':41.6}}
        actual={'game_id':self.gid,'player_id':'p','stat_key':'rushing_yards','projection':42,'actual':50}
        batch={'game_id':self.gid,'player_id':'p','market':'rushing_yards','generated_at_utc':'2026-11-20T00:00:00+00:00','predictions':{'current':41.6},'selected':None}
        snap.update({'dk_line':45.5,'dk_captured_at':'2026-11-20T00:52:00+00:00'})
        d=build([],[],[actual],[snap],[hist],[batch]);self.assertEqual(d['weeks'][0]['markets'][0]['winner'],'regular')
        self.assertEqual(d['weeks'][0]['markets'][0]['details'][0]['position'],'RB')
        self.assertEqual(d['weeks'][0]['markets'][0]['regular_hits']['misses'],1)
        self.assertEqual(d['weeks'][0]['markets'][0]['ml_hits']['misses'],1)
        actual['projection']=41
        self.assertEqual(build([],[],[actual],[snap],[hist],[batch])['weeks'],[])
        actual['projection']=42;batch['predictions']['current']=30
        self.assertEqual(build([],[],[actual],[snap],[hist],[batch])['weeks'],[])

class CountLineageTests(unittest.TestCase):
    def setUp(self):
        self.row={'game_id':'2026_13_KC_LA','player_id':'p','player':'Player',
                  'market':'player_receptions','projection':4,'count_source_sha256':'1'*64,
                  'captured_at':'2026-12-03T23:25:00Z','saved_at_utc':'2026-12-04T00:45:00Z',
                  'kickoff':'2026-12-04T01:15:00Z','dk_line':3.5,'dk_captured_at':'2026-12-04T00:33:00Z'}
        self.batch={'game_id':self.row['game_id'],'player_id':'p','market':'player_receptions',
                    'kickoff_utc':self.row['kickoff'],'count_source_sha256':'1'*64,'source_commit':'a'*40,
                    'source_forecast_at_utc':'2026-12-03T23:00:00Z','generated_at_utc':'2026-12-03T23:20:00Z',
                    'published_at_utc':'2026-12-03T23:21:00Z','predictions':{'ridge':3.2},
                    'selected':{'model':'ridge','samples':11}}
        self.final={'game_id':self.row['game_id'],'player_id':'p','stat_key':'receptions','projection':4,'actual':5}

    def report(self,row,batch=None,recoveries=()):
        return build([],[],[self.final],[row],[],[batch] if batch else [],count_recoveries=recoveries)

    def test_unchanged_republish_is_graded_from_embedded_pregame_proof(self):
        good={**self.row,'count_ml_card_evidence':self.batch}
        d=self.report(good)['weeks'][0]['markets'][0]['details'][0]
        self.assertEqual((d['regular_pick_result'],d['ml_pick_result'],d['evidence_source']),('hit','miss','official_lock'))
        for change in ({'count_source_sha256':'2'*64},{'kickoff_utc':'2026-12-04T02:00:00Z'},
                       {'published_at_utc':'2026-12-04T00:46:00Z'},{'published_at_utc':None},
                       {'source_commit':None},{'generated_at_utc':'2026-12-03T22:59:59Z'}):
            with self.subTest(change=change):
                self.assertEqual(self.report({**good,'count_ml_card_evidence':{**self.batch,**change}})['weeks'],[])

    def test_recovery_is_bound_to_the_exact_old_lock(self):
        row={k:v for k,v in self.row.items() if k!='count_source_sha256'}
        cert={'lock':row,'count_source_sha256':'1'*64,'batch':self.batch}
        self.assertEqual(self.report(row,self.batch)['weeks'],[])
        results=self.report(row,self.batch,[cert])['weeks'][0]['markets'][0]['details']
        self.assertEqual(results[0]['evidence_source'],'recovered_count_source')
        shifted={**row,'saved_at_utc':'2026-12-04T00:45:01Z'}
        self.assertEqual(self.report(shifted,self.batch,[cert])['weeks'],[])
        self.assertEqual(self.report({**row,'saved_at_utc':row['kickoff']},self.batch,[cert])['weeks'],[])

if __name__=='__main__': unittest.main()



