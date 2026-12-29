import json
import io
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
from urllib.error import HTTPError
from live import parlay_budget as b
from college import market_trial as trial
from tools.cfb_backup_marker import eligible

NOW=datetime(2027,1,3,18,tzinfo=timezone.utc)
DEMAND={"nfl":0,"ncaaf":0,"ncaam":0}


def state():
    return b.normalized_state({"schema":1,"month":"2026-12"},NOW.strftime("%Y-%m"))


class BudgetTests(unittest.TestCase):
    def test_december_no_calls(self):
        with patch.object(b,"utcnow",return_value=b.HOLD_UNTIL-timedelta(seconds=1)), patch.object(b,"urlopen") as net, patch.object(b,"GithubLedger") as ledger:
            with self.assertRaises(b.BudgetDenied):
                b.request_json("https://parlay-api.com/v1/sports/americanfootball_nfl/odds",key="test",sport="nfl",kind="game",slots=["day:2026-12-31"])
            net.assert_not_called()
            ledger.assert_not_called()

    def test_dedup_and_categories(self):
        s=state(); day=b.daily_slot(NOW); k=b.group_slots([NOW+timedelta(minutes=40)],NOW)
        first=b.decide(s,"nfl","game",[day],NOW,0,1000,DEMAND)
        with self.assertRaises(b.BudgetDenied):
            b.decide(s,"nfl","game",[day],NOW,0,1000,DEMAND)
        b.decide(s,"nfl","props",[day],NOW,0,1000,DEMAND)
        b.decide(s,"nfl","game",k,NOW,0,1000,DEMAND)
        with self.assertRaises(b.BudgetDenied):
            b.decide(s,"nfl","game",k,NOW,0,1000,DEMAND)
        self.assertEqual(s["reserved_credits"],9)
        self.assertEqual(s["by_sport"]["nfl"],9)
        self.assertIn(first,s["reservations"])

    def test_daily_reserve_and_hard_cap(self):
        s=state()
        with self.assertRaises(b.BudgetDenied):
            b.decide(s,"ncaam","game",[b.daily_slot(NOW)],NOW,899,101,DEMAND)
        k=b.group_slots([NOW+timedelta(minutes=35)],NOW)
        b.decide(s,"ncaam","game",k,NOW,977,23,DEMAND)
        k2=b.group_slots([NOW+timedelta(minutes=40)],NOW)
        with self.assertRaises(b.BudgetDenied):
            b.decide(s,"nfl","game",k2,NOW,989,11,DEMAND)
        with self.assertRaises(b.BudgetDenied):
            b.decide(s,"nfl","game",k2,NOW,999,1,DEMAND)

    def test_dynamic_future_demand(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); paths={k:root/k for k in b.SPORTS}
            for k,p in paths.items():
                p.write_text(json.dumps({"games" if k=="nfl" else "upcoming":[]}))
            k=(NOW+timedelta(days=1)).isoformat()
            paths["nfl"].write_text(json.dumps({"games":[{"kickoff_utc":k},{"kickoff_utc":k}]}))
            paths["ncaaf"].write_text(json.dumps({"upcoming":[{"kickoff":k}]}))
            d=b.forecast_demand(NOW,state(),paths)
            self.assertEqual(d,{"nfl":6,"ncaaf":3,"ncaam":0})
            paths["nfl"].write_text('{"games":[]}')
            paths["ncaaf"].write_text('{"upcoming":[]}')
            self.assertEqual(b.forecast_demand(NOW,state(),paths),DEMAND)
        with self.assertRaises(b.BudgetDenied):
            b.decide(state(),"ncaam","game",[b.daily_slot(NOW)],NOW,880,120,{"nfl":18,"ncaaf":6,"ncaam":0})
        b.decide(state(),"ncaam","game",[b.daily_slot(NOW)],NOW,880,120,DEMAND)

    def test_cas_conflict_rechecks(self):
        ledger=object.__new__(b.GithubLedger)
        a=state(); c=state(); slot=b.daily_slot(NOW)
        b.decide(c,"nfl","game",[slot],NOW,0,1000,DEMAND)
        with patch.object(ledger,"read",side_effect=[(a,"sha1"),(c,"sha2")]), patch.object(ledger,"write",side_effect=HTTPError("",409,"conflict",{},None)) as write, patch.object(b.time,"sleep"):
            with self.assertRaises(b.BudgetDenied):
                ledger.change(lambda d:b.decide(d,"nfl","game",[slot],NOW,0,1000,DEMAND))
            self.assertEqual(write.call_count,1)

    def test_provider_remaining_missing_denies(self):
        with patch.object(b,"utcnow",return_value=NOW),patch.object(b,"GithubLedger",return_value=Mock()),patch.object(b,"provider_usage",side_effect=b.BudgetDenied("bad count")),patch.object(b,"urlopen") as net:
            with self.assertRaises(b.BudgetDenied):
                b.request_json("https://parlay-api.com/v1/sports/americanfootball_ncaaf/odds?regions=us&bookmakers=draftkings&markets=h2h,spreads,totals",key="test",sport="ncaaf",kind="game",slots=[b.daily_slot(NOW)])
            net.assert_not_called()

    def test_one_paid_call_after_atomic_reservation(self):
        s=state()
        ledger=Mock()
        ledger.change.side_effect=lambda fn:fn(s)
        response=io.StringIO("[]")
        response.headers={"x-requests-last":"3","x-requests-remaining":"997"}
        url="https://parlay-api.com/v1/sports/americanfootball_ncaaf/odds?regions=us&bookmakers=draftkings&markets=h2h,spreads,totals"
        with patch.object(b,"utcnow",return_value=NOW),patch.object(b,"GithubLedger",return_value=ledger),patch.object(b,"provider_usage",return_value=(0,1000)),patch.object(b,"forecast_demand",return_value=DEMAND),patch.object(b,"urlopen",return_value=response) as net:
            payload,_=b.request_json(url,key="test-secret",sport="ncaaf",kind="game",slots=[b.daily_slot(NOW)])
            self.assertEqual(payload,[])
            self.assertEqual(s["reserved_credits"],3)
            self.assertEqual(s["provider_remaining_after"],997)
            self.assertTrue(next(iter(s["reservations"].values()))["finished"])
            with self.assertRaises(b.BudgetDenied):
                b.request_json(url,key="test-secret",sport="ncaaf",kind="game",slots=[b.daily_slot(NOW)])
            self.assertEqual(net.call_count,1)
            self.assertNotIn("test-secret",json.dumps(s))

    def test_route_cost_whitelist(self):
        url="https://parlay-api.com/v1/sports/americanfootball_nfl/odds?regions=us&bookmakers=draftkings&markets=h2h,spreads,totals"
        self.assertTrue(b.valid_paid_route(url,"nfl","game"))
        self.assertFalse(b.valid_paid_route(url.replace("regions=us","regions=us,uk"),"nfl","game"))
        self.assertFalse(b.valid_paid_route(url.replace("h2h","h2h,player_points"),"nfl","game"))
        self.assertFalse(b.valid_paid_route(url.replace("parlay-api.com","example.com"),"nfl","game"))
        self.assertTrue(b.valid_paid_route("https://parlay-api.com/v1/sports/americanfootball_nfl/props?bookmakers=draftkings&limit=10000","nfl","props"))

    def test_college_slots_batch_and_closed(self):
        g=lambda i,d:SimpleNamespace(id=i,scores=None,kickoff=NOW+timedelta(minutes=d))
        a,c,d=g("1",45),g("2",30),g("3",75)
        self.assertEqual(len(b.college_slots([a,c,d],NOW,lambda x:x.kickoff,{})),2)
        self.assertEqual(b.college_slots([d],NOW,lambda x:x.kickoff,{}),[b.daily_slot(NOW)])
        self.assertEqual(b.college_slots([],NOW,lambda x:x.kickoff,{}),[])

    def test_saved_lines_are_display_only(self):
        kick=NOW+timedelta(hours=2);g=SimpleNamespace(home_id="1",away_id="2")
        q={"event_id":"event","observed":(NOW-timedelta(days=1)).isoformat(),"quoted":(NOW-timedelta(days=1,minutes=1)).isoformat(),"values":[-5.5]}
        r={"kickoff":kick.isoformat(),"teams":["1","2"],"early":{"spread":q},"markets":{}}
        result=trial.saved_display_quote(r,g,kick,NOW)
        self.assertEqual(result["home_spread"],-5.5)
        self.assertTrue(result["display_only"])
        self.assertIsNone(trial.snapshot(result,"spread",kick,NOW))
        self.assertFalse(trial.saved_display_quote(r,g,kick+timedelta(minutes=1),NOW))
        self.assertFalse(trial.saved_display_quote(r,SimpleNamespace(home_id="2",away_id="1"),kick,NOW))

    def test_marker_and_routing(self):
        example={"schema":1,"requested_at_utc":NOW.isoformat(),"reason":"known missing locks"}
        self.assertTrue(eligible(example,NOW))
        self.assertFalse(eligible(example,NOW+timedelta(minutes=16)))
        self.assertFalse(eligible(dict(example,requested_at_utc=None),NOW))
        self.assertFalse(eligible(dict(example,schema=True),NOW))
        self.assertFalse(eligible(dict(example,requested_at_utc=(b.HOLD_UNTIL-timedelta(minutes=1)).isoformat()),b.HOLD_UNTIL-timedelta(minutes=1)))
        source=Path(".github/workflows/college-football.yml").read_text()
        wrapper=Path(".github/workflows/college-football-backup.yml").read_text()
        self.assertIn('if [ "$MODE" = "schedule" ] || [ "$BACKUP" = "true" ]; then\n            python -m college.project --scheduled',source)
        self.assertIn("paths: ['.github/triggers/ncaaf-refresh.json']",wrapper)
        self.assertIn("uses: ./.github/workflows/college-football.yml",wrapper)
        for path in ("college-football","college-basketball","capture-game-pregame","daily-dk-player-props","cfp-first-round"):
            self.assertIn("PARLAY_BUDGET_TOKEN:",Path(".github/workflows/"+path+".yml").read_text())


if __name__=="__main__":
    unittest.main()
