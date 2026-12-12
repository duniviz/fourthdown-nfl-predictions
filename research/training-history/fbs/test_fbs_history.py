from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from unittest import TestCase
import fbs_history as h
class TrainingCutoffTests(TestCase):
    def setUp(self):
        self.cutoff=datetime(2026,11,23,tzinfo=timezone.utc)
    def row(self, season, hours, scores=(17,14)):
        return SimpleNamespace(season=season,time=self.cutoff+timedelta(hours=hours),scores=scores),[],()
    def test_excludes_future_unsettled_and_nonfinal(self):
        older=self.row(2026,-8)
        self.assertEqual(h.past_rows([older,self.row(2026,-7),self.row(2026,10),self.row(2026,-15,None)],self.cutoff),[older])
    def test_season_forward_does_not_train_on_holdout_labels(self):
        older=self.row(2025,-8000)
        self.assertEqual(h.past_rows([older,self.row(2026,-20)],self.cutoff,before_season=2026),[older])
    def test_recent_window_only_changes_label_rows_not_features(self):
        older=self.row(2021,-50000)
        newest=self.row(2025,-9000)
        self.assertEqual(h.past_rows([older,newest],self.cutoff,first=2022),[newest])
