import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from college import market_trial as trial
from college_basketball import project as mb

K = datetime(2099, 1, 1, 2, tzinfo=timezone.utc)
DATE = lambda g:g.date


class MarketTrialTests(unittest.TestCase):
    def setUp(self):
        self.g = mb.Game("g", 2099, K, "Alpha", "Beta", False, None, "11", "22")
        self.records = {}

    def run_capture(self, minutes, spread, total, event="dk", *, game=None, observed=None, processing_lag=0, **extras):
        g=game or self.g
        now=K-timedelta(minutes=minutes)
        seen=now if observed is None else K-timedelta(minutes=observed)
        lines={"event_id":event,"source":"DraftKings via ParlayAPI","observed_at":seen.isoformat(),
               "home_spread":spread,"total":total,"home_moneyline":-111,"away_moneyline":101,
               **{f+"_updated_at":seen.isoformat() for f in ("home_spread","total","moneyline")},**extras}
        row={"id":g.id,"lines":lines,"regular":{"home_margin":1,"total":141},"ml":{"home_margin":1,"total":141}}
        return trial.capture(self.records,[row],[g],now,DATE,lambda:now+timedelta(minutes=processing_lag))

    def test_different_earlier_spread_and_total_can_flip_picks(self):
        self.run_capture(100,-9,157)
        self.run_capture(42,-3,145)
        lock=self.records["g"]["markets"]["spread"]
        self.assertEqual(lock["quote"]["values"],[-3])
        self.assertEqual(lock["input"]["values"],[-9])
        self.run_capture(25,-7,159)
        self.assertEqual(lock,self.records["g"]["markets"]["spread"])
        summary=trial.capture(self.records,[],[replace(self.g,scores=(80,74))],K+timedelta(hours=3),DATE)
        for market in ("spread","total"):
            s=summary[market]
            self.assertEqual((s["paired"]["games"],s["paired"]["ml_hits"],s["paired"]["hybrid_hits"]),
                             (1,0,1))
            self.assertEqual(s["paired"]["hybrid_disagreement_hits"],1)
        self.assertEqual(summary["winner"]["paired"]["draftkings_hits"],1)

    def test_no_late_capture_or_unverified_quote(self):
        self.run_capture(40,-3,145,processing_lag=35)
        self.run_capture(7,-3,145)
        self.run_capture(-2,-3,145)
        self.run_capture(30,-3,145,source="Other")
        self.run_capture(30,-3,145,event=None)
        self.run_capture(30,-3,145,observed=31,home_spread_updated_at=K.isoformat(),
                         moneyline_updated_at=K.isoformat(),total_updated_at=K.isoformat())
        self.assertEqual(self.records,{})

    def test_missing_or_mismatched_early_quote_never_substitutes_later_quote(self):
        self.run_capture(100,-9,157,event="unrelated")
        self.run_capture(42,-3,145)
        summary=trial.capture(self.records,[],[replace(self.g,scores=(74,71))],K+timedelta(hours=3),DATE)
        self.assertEqual(summary["winner"]["models"]["hybrid"]["unavailable"],1)
        self.assertEqual(summary["spread"]["models"]["ml"]["push"],1)
        self.assertEqual(summary["total"]["paired"]["games"],0)

    def test_partial_markets_retry_and_mismatched_final_is_not_graded(self):
        self.run_capture(38,-3,None)
        self.assertTrue(trial.picks_due([self.g],self.records,K-timedelta(minutes=25),DATE))
        self.run_capture(25,-4,150)
        self.assertEqual(self.records["g"]["markets"]["spread"]["quote"]["values"],[-3])
        self.assertFalse(trial.picks_due([self.g],self.records,K-timedelta(minutes=20),DATE))
        final=replace(self.g,date=K+timedelta(hours=2),scores=(74,70))
        self.assertEqual(trial.capture(self.records,[],[final],K+timedelta(hours=4),DATE)["spread"]["graded"],0)
        final=replace(final,date=K)
        self.assertTrue(trial.finals_due([final],self.records,DATE))
        trial.capture(self.records,[],[final],K+timedelta(hours=4),DATE)
        self.assertFalse(trial.finals_due([final],self.records,DATE))

    def test_only_summary_reaches_the_audience(self):
        grade={"winner":"hit","spread":"miss","total":"unavailable"}
        tally=trial.legacy_summary([{"lines":{"home_moneyline":-150,"away_moneyline":125,"home_spread":-2},
                                    "grades":{"regular":grade,"ml":grade},"id":"private-row"}])
        self.assertEqual(tally["winner"]["regular_hits"],1)
        self.assertEqual(tally["spread"]["games"],1)
        self.assertNotIn("private-row",str(tally))
