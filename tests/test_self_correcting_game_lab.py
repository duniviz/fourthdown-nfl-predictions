import unittest
from datetime import datetime,timedelta,timezone
from tools import self_correcting_game_lab as m

NOW=datetime(2026,12,22,18,tzinfo=timezone.utc)
def sample(i,when,actual=10):
    return m.row(str(i),2026,when,[3,45],[5,44],[actual,48],'margin',4)

class SelfCorrectingTests(unittest.TestCase):
    def test_later_outcomes_cannot_change_prior_prediction(self):
        history=[sample(i,NOW-timedelta(days=80-i),actual=8) for i in range(40)]
        current=sample('future',NOW+timedelta(hours=1))
        first=m.fit_corrections(history,'margin','nfl',NOW)
        contaminated=history+[sample('unplayed',NOW+timedelta(days=1),actual=999),sample('not_final',NOW-timedelta(hours=2),actual=-999)]
        next_fit=m.fit_corrections(contaminated,'margin','nfl',NOW)
        self.assertEqual(first['n'],next_fit['n'])
        self.assertEqual(m.forecast(current,'margin','nfl',first),m.forecast(current,'margin','nfl',next_fit))
    def test_insufficient_evidence_abstains(self):
        fit=m.fit_corrections([sample(1,NOW-timedelta(days=1))],'margin','ncaaf',NOW)
        self.assertIsNone(fit)
        self.assertNotIn('ml_ridge',m.forecast(sample(2,NOW),'margin','ncaaf',fit))
    def test_correction_is_capped_and_learns_bias(self):
        rs=[sample(i,NOW-timedelta(days=60-i),actual=30) for i in range(40)]
        fit=m.fit_corrections(rs,'margin','nfl',NOW)
        pred=m.forecast(sample('next',NOW),'margin','nfl',fit)
        self.assertGreater(pred['ml_ridge'],pred['ml'])
        self.assertLessEqual(pred['ml_ridge']-pred['ml'],8)
    def test_snapshot_preserves_original_and_refuses_started_games(self):
        kickoff=(NOW+timedelta(hours=1)).isoformat()
        row={'id':'abc','season':2026,'home':'H','away':'A','kickoff':kickoff,'source_forecast_at':(NOW-timedelta(hours=1)).isoformat(),'markets':{'margin':{'forecasts':{'ml':5,'regular':4,'ml_ridge':6},'line':4,'quoted_at':NOW.isoformat(),'observed_at':NOW.isoformat()}}}
        a=m.snapshot_updates([],'nfl',{'upcoming':[row]},NOW)
        row['markets']['margin']['forecasts']['ml_ridge']=15
        b=m.snapshot_updates(a,'nfl',{'upcoming':[row]},NOW+timedelta(minutes=10))
        self.assertEqual(a,b)
        self.assertEqual(b[0]['forecasts']['ml_ridge'],6)
        self.assertEqual(m.snapshot_updates([],'nfl',{'upcoming':[row]},NOW+timedelta(hours=1)),[])
    def test_pushes_and_no_picks_are_not_losses(self):
        a=sample(1,NOW,actual=4);b=sample(2,NOW,actual=7)
        result=m.summarize([a,b],[{'regular':3,'ml':5,'ml_ridge':6},{'regular':3,'ml':5,'ml_ridge':4}],'margin')['ml_ridge']
        self.assertEqual(result['dk']['pushes'],1)
        self.assertEqual(result['dk']['no_pick'],1)
        self.assertEqual(result['dk']['decisions'],0)
    def test_seed_never_used_before_its_training_date(self):
        seed={'sport':'ncaaf','trained_at':NOW.isoformat(),'markets':{'margin':{'samples':1000,'last_available':(NOW-timedelta(days=1)).isoformat(),'mean':[0]*10,'scale':[1]*10,'coef':[0]*10,'intercept':2}}}
        r=sample('new',NOW+timedelta(days=1))
        self.assertIsNone(m.seed_forecast(r,'margin','ncaaf',seed,NOW-timedelta(seconds=1)))
        self.assertEqual(m.seed_forecast(r,'margin','ncaaf',seed,NOW),7)

if __name__=='__main__':unittest.main()
