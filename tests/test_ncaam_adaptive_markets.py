import copy
import unittest
from datetime import datetime, timedelta, timezone

from college import market_trial as trial
from college_basketball import adaptive_markets as adaptive
from college_basketball.project import Game


def quote(event, values, observed):
    return {"event_id": event, "values":values, "observed":observed.isoformat(),
            "quoted":(observed-timedelta(minutes=1)).isoformat()}


def record(tip, event, i):
    at=tip-timedelta(minutes=30)
    earlier=tip-timedelta(hours=3)
    model={"regular":[3.0+i%5+4*(i%2),140.0+i%7],"ml":[4.0+i%5+4*(i%2),142.0+i%7]}
    values={"winner":[-150.0,130.0],"total":[145.0],"spread":[-3.5]}
    early={m:quote(event,v,earlier) for m,v in values.items()}
    locks={m:{"captured":at.isoformat(),"quote":quote(event,v,at),"input":early[m],
              "earlier_spread_quote":early["spread"] if m=="winner" else None,
              "earlier_spread":-3.5 if m=="winner" else None,
              "models":model,"variant":"baseline"} for m,v in values.items()}
    return {"kickoff":tip.isoformat(),"teams":["1","2"],"early":early,"markets":locks,
            "final":[80,70] if i%2 else [61,75]}


class AdaptiveMarketsTests(unittest.TestCase):
    now=datetime(2026,12,30,21,tzinfo=timezone.utc)

    def history(self):
        return {str(i):record(self.now-timedelta(days=12,hours=i),str(i),i) for i in range(120)}

    def test_weekly_only_prior_finals_and_stable_cached_fit(self):
        h=self.history()
        h["future"]=record(self.now+timedelta(days=1),"future",1)
        h["late"]=record(adaptive.week_start(self.now)-timedelta(hours=1),"late",1)
        p=adaptive.prepare(h,None,self.now,2027)
        self.assertEqual(p["models"]["winner"]["games"],120)
        self.assertEqual(p["models"]["total"]["games"],120)
        h["extra"]=record(self.now-timedelta(days=10),"extra",1)
        self.assertEqual(adaptive.prepare(h,p,self.now+timedelta(days=1),2027),p)
        nxt=adaptive.prepare(h,p,self.now+timedelta(days=7),2027)
        self.assertGreater(nxt["models"]["winner"]["games"],120)
        self.assertNotEqual(nxt["digest"],p["digest"])

    def test_fewer_than_100_or_nondecisive_finals_no_model(self):
        h=dict(list(self.history().items())[:80])
        self.assertEqual(adaptive.prepare(h,None,self.now,2027)["models"],{})
        h=self.history()
        for r in h.values():r["final"]=[75,70]  # exact total push
        self.assertNotIn("total",adaptive.prepare(h,None,self.now,2027)["models"])

    def test_exact_quote_recommend_capture_grade_and_preserve_scores(self):
        h=self.history(); p=adaptive.prepare(h,None,self.now,2027)
        tip=self.now+timedelta(minutes=30); game=Game("target",2027,tip,"A","B",False,None,"1","2")
        earlier=tip-timedelta(hours=3)
        old={"kickoff":tip.isoformat(),"teams":["1","2"],"markets":{},"early":{
            "spread":quote("target",[-3.5],earlier),"total":quote("target",[144.0],earlier),
            "winner":quote("target",[-150.0,130.0],earlier)}}
        lines={"source":"DraftKings via ParlayAPI","event_id":"target","observed_at":self.now.isoformat(),
               "home_moneyline":-150.0,"away_moneyline":130.0,"home_spread":-4.0,"total":145.5,
               **{k+"_updated_at":self.now.isoformat() for k in ("moneyline","home_spread","total")}}
        row={"id":"target","lines":lines,"regular":{"home_margin":3.0,"total":140.0},
             "ml":{"home_margin":4.0,"total":142.0},"picks":{"ml":{"winner":"home","spread":"away","total":"under"}}}
        before=copy.deepcopy(row)
        rec=adaptive.recommend(row,old,game,p,self.now)
        self.assertEqual(set(rec),{"winner","total"})
        self.assertEqual(row,before)
        row["ml_learned"]=rec
        records={"target":old}
        trial.capture(records,[row],[game],self.now,lambda g:g.date)
        for m in rec:
            lock=records["target"]["markets"][m]
            self.assertEqual(lock["learned_ml"],rec[m])
            self.assertEqual(lock["models"]["ml"],[4.0,142.0])
        snapshot=copy.deepcopy(records)
        # No change to a frozen receipt on later captures.
        row["ml_learned"]={}
        trial.capture(records,[row],[game],self.now+timedelta(minutes=5),lambda g:g.date)
        self.assertEqual(records,snapshot)
        finished=Game("target",2027,tip,"A","B",False,(80,70),"1","2")
        trial.capture(records,[],[finished],tip+timedelta(hours=8),lambda g:g.date)
        for m,s in adaptive.summarize(records).items():
            self.assertEqual(s["saved"],1)
            self.assertEqual(s["hit"]+s["miss"],1)
            self.assertEqual(s["pending"],0)

    def test_changed_or_stale_quote_and_wrong_identity_no_prediction(self):
        h=self.history(); policy=adaptive.prepare(h,None,self.now,2027)
        tip=self.now+timedelta(minutes=30); game=Game("target",2027,tip,"A","B",False,None,"1","2")
        old=record(tip,"target",1);old["markets"]={}
        early=old["early"]
        lines={"source":"DraftKings via ESPN","event_id":"target","observed_at":self.now.isoformat(),
               "home_moneyline":-150.0,"away_moneyline":130.0,"total":145.5,
               "moneyline_updated_at":self.now.isoformat(),"total_updated_at":self.now.isoformat()}
        row={"lines":lines,"regular":{"home_margin":3.0,"total":140.0},"ml":{"home_margin":4.0,"total":142.0}}
        self.assertFalse(adaptive.recommend(row,old,game,policy,self.now))
        lines["source"]="DraftKings via ParlayAPI";lines["event_id"]="wrong"
        self.assertFalse(adaptive.recommend(row,old,game,policy,self.now))
        lines["event_id"]="target";old["teams"]=["2","1"]
        self.assertFalse(adaptive.recommend(row,old,game,policy,self.now))
        old["teams"]=["1","2"];lines["observed_at"]=(self.now-timedelta(hours=3)).isoformat()
        self.assertFalse(adaptive.recommend(row,old,game,policy,self.now))

if __name__=="__main__":
    unittest.main()
