import unittest
from unittest.mock import patch
import pandas as pd
import study

class StudyTest(unittest.TestCase):
    def test_pass_touchdown_credits_receiver_as_scorer_and_one_team_td(self):
        defaults={c:0 for c in study.COLS}
        play={**defaults,'game_id':'g','season':2026,'week':1,'posteam':'A','defteam':'B','yardline_100':4,'play_type':'pass','pass_attempt':1,'touchdown':1,'pass_touchdown':1,'td_player_id':'receiver','receiver_player_id':'receiver','passer_player_id':'qb','rusher_player_id':None}
        no_play={**play,'play_type':'no_play'}
        with patch.object(study.pd,'read_parquet',return_value=pd.DataFrame([play,no_play])):
            q,t=study.read_pbp('fixture')
        q=q.set_index('player_id')
        self.assertEqual(q.loc['qb','pass_td'],1)
        self.assertTrue(pd.isna(q.loc['qb','actual_any_td_count']))
        self.assertEqual(q.loc['receiver','actual_any_td_count'],1)
        self.assertEqual(t.iloc[0].team_off_td,1)
    def test_prior_week_features_exclude_current_week(self):
        x=pd.DataFrame({'season':[2026]*4,'team':['A']*4,'td':[1,3,2,100]})
        prior=study.past_roll(x,['season','team'],'td')
        self.assertEqual(prior.iloc[-1],2)
    def test_brier_and_probability_bins(self):
        r=study.eval_score([1,0],[.8,.2],[.8,.2])
        self.assertEqual(r['correct_at_half'],2)
        self.assertAlmostEqual(r['brier'],.04)
        self.assertEqual(sum(b['n'] for b in r['probability_bins']),2)

if __name__=='__main__':unittest.main()
