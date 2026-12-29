import json, tempfile, unittest, types, sys
import numpy as np
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from tools import ml_card_rotation as rot

class WeeklySelectionTests(unittest.TestCase):
    def rows(self):
        rows=[];actual={}
        for i in range(12):
            gid=f'2026_10_A{i}_B{i}';key=(gid,'p','passing_yards')
            rows.append({'game_id':gid,'player_id':'p','market':'passing_yards','model_version':'same-refresh-v1',
               'generated_at_utc':'2026-11-08T17:00:00+00:00','kickoff_utc':'2026-11-08T18:00:00+00:00',
               'predictions':{'ridge':110,'random_forest':100,'gradient_boosting':120,'xgboost':130,'current':115}})
            actual[key]=100
        return rows,actual
    def test_latest_week_chooses_same_rows_and_drops_duplicate(self):
        rows,actual=self.rows(); result=rot.select(rows,actual,(2026,11))['passing_yards']
        self.assertEqual(result['model'],'random_forest');self.assertEqual(result['samples'],12)
        result=rot.select(rows+[rows[0]],actual,(2026,11))['passing_yards']
        self.assertEqual(result['samples'],11)
    def test_existing_card_is_retained_when_it_wins(self):
        rows,actual=self.rows()
        for row in rows:row['predictions']['current']=100
        self.assertEqual(rot.select(rows,actual,(2026,11))['passing_yards']['model'],'current')
    def test_missing_model_or_late_capture_never_selects(self):
        rows,actual=self.rows()
        for r in rows:r['predictions'].pop('xgboost')
        self.assertEqual(rot.select(rows,actual,(2026,11)),{})
        rows,actual=self.rows()
        for r in rows:r['generated_at_utc']='2026-11-08T17:46:00+00:00'
        self.assertEqual(rot.select(rows,actual,(2026,11)),{})
    def test_same_or_future_week_cannot_train_selection(self):
        rows,actual=self.rows();self.assertEqual(rot.select(rows,actual,(2026,10)),{})
    def test_conflicting_actual_is_excluded(self):
        key=('2026_10_A_B','p','passing_yards')
        result=rot.actuals([{'game_id':key[0],'player_id':'p','stat_key':key[2],'actual':1},
                            {'game_id':key[0],'player_id':'p','stat_key':key[2],'actual':2}],[])
        self.assertNotIn(key,result)
    def test_full_batch_switches_after_matched_week_and_freezes(self):
        class Model:
            def __init__(self, v):self.v=v
            def predict(self, x):return np.array([self.v for _ in x])
        previous,actual=self.rows()
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'backtests').mkdir()
            (root/'backtests/player-predictions.csv').write_text('season,week,market,new,old,actual\n')
            def put(name,obj):(root/name).write_text(json.dumps(obj))
            put('ml-card-batches.json',{'rows':previous})
            put('player-results.json',{'rows':[{'game_id':k[0],'player_id':k[1],'stat_key':k[2],'actual':v} for k,v in actual.items()]})
            put('game-official-results.json',{'rows':[]})
            put('weekly-shadow-forecasts.json',{'rows':[]})
            kick='2026-11-20T18:00:00+00:00';gid='2026_11_A_B'
            put('live-v2.json',{'season':2026,'week':11,'generated_at_utc':'2026-11-18T10:00:00+00:00','games':[{'game_id':gid,'kickoff_utc':kick,'game_ml_shadow':{'markets':{'game_total':{'candidate':40},'game_margin_home':{'candidate':4}}}}]})
            put('player-research.json',{'season':2026,'week':11,'generated_at_utc':'2026-11-18T10:00:00+00:00','players':[{'game_id':gid,'player_id':'new','stat_key':'passing_yards','projection':200,'player_ml_shadow':{'candidate':205}}]})
            count_feed_time='2026-11-18T10:10:00+00:00'
            count={"game_id":gid,"player_id":"counter","market_key":"player_receptions","projection":4.2}
            put('count-projections.json',{'season':2026,'week':11,'generated_at_utc':count_feed_time,'players':[count]})
            models={n:Model(200+i) for i,n in enumerate(rot.NAMES)}
            game_models={m:{'ml_'+n:Model(30+i) for i,n in enumerate(rot.NAMES)} for m in rot.GAME}
            nfl=types.SimpleNamespace(load_schedules=lambda years:types.SimpleNamespace(to_dicts=lambda:[]))
            with patch.object(rot,'DATA',root),patch.object(rot,'train_games',return_value=({},game_models)),patch.object(rot,'train_yards',return_value={'passing_yards':models}),patch.object(rot,'count_models',return_value={'player_receptions':models}),patch.object(rot,'game_features',return_value=[1,2,3,4,11]),patch.dict(sys.modules,{'nflreadpy':nfl}):
                rot.run(datetime(2026,11,18,11,tzinfo=timezone.utc))
                report=json.loads((root/'ml-card-rotation.json').read_text())
                self.assertEqual(report['decisions']['passing_yards']['model'],'random_forest')
                row=next(r for r in report['candidates'] if r['player_id']=='new')
                self.assertEqual(row['predictions']['random_forest'],201)
                self.assertEqual(row['predictions']['current'],205)
                count_row=next(r for r in report['candidates'] if r['player_id']=='counter')
                self.assertEqual(count_row['count_source_sha256'],rot.count_row_hash(count))
                self.assertEqual(count_row['source_forecast_at_utc'],count_feed_time)
                first=json.loads((root/'ml-card-batches.json').read_text())
                frozen=next(r for r in first['rows'] if r['player_id']=='new')
                rot.run(datetime(2026,11,20,17,50,tzinfo=timezone.utc))
                after=json.loads((root/'ml-card-batches.json').read_text())
                self.assertEqual(next(r for r in after['rows'] if r['player_id']=='new'),frozen)
                history=json.loads((root/'ml-card-batch-history.json').read_text())['rows']
                self.assertIn(frozen,history)
                display=json.loads((root/'ml-card-rotation.json').read_text())['candidates']
                self.assertEqual(next(r for r in display if r['player_id']=='new'),frozen)

    def test_count_only_refresh_preserves_other_markets_and_proves_exact_lineage(self):
        from tools.weekly_card_comparison import verified_count_card
        class Model:
            def predict(self,x):return np.array([4.7]*len(x))
        gid='2026_11_A_B';kick='2026-11-20T18:00:00+00:00'
        source='2026-11-20T16:00:00+00:00';old='2026-11-20T15:00:00+00:00'
        count={'game_id':gid,'player_id':'counter','market_key':'player_receptions','projection':4.2}
        old_count={**count,'projection':3.2}
        market=count['market_key']
        other={'game_id':gid,'player_id':'qb','market':'passing_yards','kickoff_utc':kick,
               'generated_at_utc':old,'predictions':{'current':200}}
        previous={**other,'player_id':'counter','market':market,'count_source_sha256':rot.count_row_hash(old_count)}
        decision={market:{'model':'ridge','samples':12}}
        models={n:Model() for n in rot.NAMES}
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            def put(name,obj):(root/name).write_text(json.dumps(obj))
            def get(name):return json.loads((root/name).read_text())
            put('live-v2.json',{'season':2026,'week':11,'generated_at_utc':old,'games':[{'game_id':gid,'kickoff_utc':kick}]})
            put('count-projections.json',{'season':2026,'week':11,'generated_at_utc':source,'players':[count]})
            put('ml-card-rotation.json',{'season':2026,'week':11,'forecast_generated_at_utc':old,
                'player_generated_at_utc':old,'count_generated_at_utc':old,'research_only':True,
                'decisions':{'passing_yards':{'model':'current'}},'candidates':[other,previous]})
            put('ml-card-batches.json',{'rows':[other,previous]})
            put('ml-card-batch-history.json',{'rows':[previous]})
            with patch.object(rot,'DATA',root),patch.object(rot,'count_models',return_value={market:models}),patch.object(rot,'select',return_value=decision):
                rot.run_counts(datetime(2026,11,20,16,5,tzinfo=timezone.utc))
                rows=get('ml-card-batches.json')['rows']
                self.assertIn(other,rows)
                refreshed=next(r for r in rows if r['market']==market)
                self.assertEqual(refreshed['count_source_sha256'],rot.count_row_hash(count))
                self.assertEqual(refreshed['source_forecast_at_utc'],source)
                report=get('ml-card-rotation.json')
                self.assertIn(other,report['candidates'])
                self.assertEqual(report['player_generated_at_utc'],old)
                self.assertEqual(report['count_generated_at_utc'],source)
                self.assertIn(previous,get('ml-card-batch-history.json')['rows'])
                # Same validation used by capture; the commit metadata is supplied by
                # committed_cards at publication rather than fabricated in production.
                saved={'game_id':gid,'player_id':'counter','market':market,
                       'count_source_sha256':rot.count_row_hash(count),'captured_at':source,
                       'saved_at_utc':'2026-11-20T17:30:00+00:00','kickoff':kick}
                proof={**refreshed,'source_commit':'a'*40,'published_at_utc':'2026-11-20T16:06:00+00:00'}
                self.assertEqual(verified_count_card(saved,[proof]),proof)
                from tools.count_prop_lineage import publication_state
                check=datetime(2026,11,20,16,6,tzinfo=timezone.utc)
                self.assertEqual(publication_state(get('live-v2.json'),get('count-projections.json'),report,check,get('ml-card-batches.json')),0)
                stale_report={**report,'forecast_generated_at_utc':'2026-11-20T14:00:00+00:00'}
                self.assertEqual(publication_state(get('live-v2.json'),get('count-projections.json'),stale_report,check),1)
                put('ml-card-rotation.json',stale_report)
                with self.assertRaisesRegex(ValueError,'mismatched'):
                    rot.run_counts(check)
                self.assertEqual(get('ml-card-rotation.json'),stale_report)
                put('ml-card-rotation.json',report)
                self.assertEqual(publication_state(get('live-v2.json'),get('count-projections.json'),report,datetime(2026,11,20,17,30,tzinfo=timezone.utc)),2)
                self.assertIsNone(verified_count_card({**saved,'count_source_sha256':rot.count_row_hash(old_count)},[proof]))
                # Training begins safely, but finishes inside T-30: leave all published evidence intact.
                from unittest.mock import MagicMock
                with patch.object(rot,'datetime',wraps=datetime) as clock:
                    clock.now.side_effect=[datetime(2026,11,20,17,29,tzinfo=timezone.utc),
                                           datetime(2026,11,20,17,30,tzinfo=timezone.utc)]
                    self.assertFalse(rot.run_counts())
                self.assertEqual(get('ml-card-rotation.json'),report)
                # New count feed after freeze cannot replace prior evidence in history.
                put('count-projections.json',{'season':2026,'week':11,'generated_at_utc':'2026-11-20T17:50:00+00:00','players':[old_count]})
                self.assertFalse(rot.run_counts(datetime(2026,11,20,17,51,tzinfo=timezone.utc)))
                self.assertEqual(next(r for r in get('ml-card-batches.json')['rows'] if r['market']==market),refreshed)
                self.assertIn(refreshed,get('ml-card-rotation.json')['candidates'])

    def test_count_workflow_publishes_source_and_evidence_in_one_commit(self):
        workflow=(Path(__file__).resolve().parents[1]/'.github/workflows/publish-count-props.yml').read_text()
        source=workflow.index('Generate projections for the published forecast week')
        generation=workflow.index('python -m tools.ml_card_rotation --counts-only')
        stage=workflow.index('git add data/count-projections.json data/ml-card-rotation.json data/ml-card-batches.json data/ml-card-batch-history.json')
        self.assertLess(source,generation)
        self.assertLess(generation,stage)
        self.assertLess(workflow.index('python -m tools.count_prop_lineage || status=$?'),stage)
        self.assertIn('COUNT_PUBLICATION_GUARD=1',workflow)
        publisher=(Path(__file__).resolve().parents[1]/'scripts/publish_with_retry.sh').read_text()
        self.assertLess(publisher.index('python -m tools.count_prop_lineage'),publisher.index('if git push'))

    def test_predict_rejects_missing_or_nonfinite_models(self):
        self.assertIsNone(rot.predict({},[1,2]))
if __name__=='__main__':unittest.main()
