import copy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from tools import ncaam_torvik_shadow as s


class TorvikShadow(unittest.TestCase):
    def setUp(self):
        self.tip = datetime(2026,12,14,1,tzinfo=timezone.utc)
        self.now = self.tip-timedelta(minutes=25)
        self.game = SimpleNamespace(date=self.tip, home_id="1", away_id="2", scores=None)
        lock={"captured":(self.now-timedelta(minutes=5)).isoformat(),
              "quote":{"event_id":"DK:game", "observed":(self.now-timedelta(minutes=6)).isoformat(),
                       "quoted":(self.now-timedelta(minutes=7)).isoformat(),"values":[-4.5]},
              "models":{"ml":[2,133]}}
        self.official={"g":{"kickoff":self.tip.isoformat(),"teams":["1","2"],"markets":{"spread":lock}}}
        self.saved={}

    def test_exact_lock_same_game_immutable_and_paired(self):
        expected=copy.deepcopy(self.official)
        s.preserve(self.official,self.saved,{"g":(self.game,[7,133])},self.now)
        self.assertEqual(expected,self.official)
        s.preserve(self.official,self.saved,{"g":(self.game,[-99,99])},self.now+timedelta(minutes=1))
        self.assertEqual([7,133],self.saved["g|spread"]["shadow"])
        self.assertEqual(0,s.summarize(self.official,self.saved)["spread"]["paired"])
        self.official["g"]["final"]=[70,63]
        spread=s.summarize(self.official,self.saved)["spread"]
        self.assertEqual((1,0,1),(spread["paired"],spread["ml_hits"],spread["shadow_hits"]))

    def test_fails_closed_on_late_wrong_game_or_stale_quote(self):
        pred={"g":(self.game,[7,133])}
        s.preserve(self.official,self.saved,pred,self.tip-timedelta(minutes=9))
        s.preserve(self.official,self.saved,{"g":(SimpleNamespace(date=self.tip,home_id="2",away_id="1",scores=None),[7,133])},self.now)
        self.official["g"]["markets"]["spread"]["quote"]["quoted"]=(self.now-timedelta(hours=5)).isoformat()
        s.preserve(self.official,self.saved,pred,self.now)
        self.assertFalse(self.saved)

    def test_push_tie_unavailable_and_changed_lines_not_counted(self):
        lock=self.official["g"]["markets"]["spread"]
        lock["quote"]["values"]=[-7]
        total=copy.deepcopy(lock)
        total["quote"]["values"]=[133]
        winner=copy.deepcopy(lock)
        winner["quote"]["values"]=[-120,110]
        self.official["g"]["markets"].update(total=total,winner=winner)
        s.preserve(self.official,self.saved,{"g":(self.game,[7,133])},self.now)
        self.official["g"]["final"]=[70,63]
        result=s.summarize(self.official,self.saved)
        self.assertEqual(1,result["spread"]["pushes"])
        self.assertEqual(1,result["total"]["pushes"])
        self.assertEqual(1,result["winner"]["ml_hits"])
        lock["quote"]["values"]=[-8]
        self.assertEqual(0,s.summarize(self.official,self.saved)["spread"]["saved"])

    def test_prior_dated_torvik_vector(self):
        g=SimpleNamespace(date=self.tip,home="Iowa",away="Indiana",neutral=False,season=2027)
        ratings={("20261212","iowa"):(125,90,68,.99),
                 ("20261212","indiana"):(95,115,72,.2)}
        v=s.torvik_features(g,ratings)
        self.assertEqual((70,1.),(v[2],v[4]))
        self.assertAlmostEqual(v[0]-3.3-15,v[3])
        self.assertIsNone(s.torvik_features(g,{("20261213","iowa"):(125,90,68,.99)}))
