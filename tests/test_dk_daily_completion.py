import copy
from datetime import datetime, timezone, timedelta
import unittest
import os
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from live.dk_daily_completion import assess,current_slate,FIELDS

NOW=datetime(2026,12,22,22,45,tzinfo=timezone.utc)
START=NOW-timedelta(minutes=10)
FRESH=START+timedelta(minutes=2)
OLD=START-timedelta(hours=1)
KICK=NOW+timedelta(days=2)
GAME={"game_id":"2026_16_NYG_DET","away":"NYG","home":"DET","kickoff_utc":KICK.isoformat()}
SLATE={"season":2026,"week":16,"generated_at_utc":OLD.isoformat(),"games":[GAME]}

def game(stamp=FRESH,**kw):
    r={"home":"DET","away":"NYG","commence_time":KICK.isoformat(),"home_team":"Detroit Lions","away_team":"New York Giants","bookmaker":"draftkings",
       "home_spread":-3.5,"total":44.5,"home_moneyline_price":-150,"away_moneyline_price":130,
       "observed_at_utc":NOW.isoformat(),"updated_at_utc":NOW.isoformat(),
       "quote_timestamp_source":"provider","provider_timestamp_status":"valid","provider_updated_at_utc":OLD.isoformat()}
    for f in FIELDS:
        r[f+"_observed_at_utc"]=stamp.isoformat()
        r[f+"_last_verified_at_utc"]=OLD.isoformat()
    return {**r,**kw}

def prop(stamp=FRESH,**kw):
    return {"player":"Cam Skattebo","market_key":"player_rush_yds","away_team":"New York Giants","home_team":"Detroit Lions","commence_time":KICK.isoformat(),
      "line":49.5,"last_update":OLD.isoformat(),"observed_at_utc":stamp.isoformat(),**kw}

def run(games=None,props=None,slate=SLATE,since=START,now=NOW):
    return assess(slate,{"bookmaker":"draftkings","games":[game()] if games is None else games},
                  {"bookmaker":"draftkings","rows":[prop()] if props is None else props},since,now)

class TestDailyCompletion(unittest.TestCase):
    def test_empty_http_200_retained_previous_rows_not_fresh(self):
        self.assertEqual(run([],[])["status"],"no_verified_refresh")
        report=run([game(OLD)],[prop(OLD)])
        self.assertFalse(report["complete"])
        self.assertEqual(report["fresh_game_markets"],0)
        self.assertEqual(report["fresh_prop_quotes"],0)
        # A fresh aggregate snapshot timestamp cannot refresh an old market.
        r=game();r.pop("total_observed_at_utc")
        self.assertFalse(run([r])["complete"])
    def test_exact_current_slate_and_market_observations(self):
        report=run()
        self.assertTrue(report["complete"])
        self.assertEqual(report["fresh_game_markets"],4)
        self.assertEqual(report["fresh_prop_quotes"],1)
        # Unchanged provider price timestamp is fine when newly observed.
        self.assertTrue(run([game(FRESH)],[prop(FRESH)])["complete"])
        for r in [game(home="GB"),game(commence_time=(KICK-timedelta(minutes=1)).isoformat()),
                  game(home_team="Green Bay Packers"),game(home_moneyline_price=None),
                  game(total=0),game(home_spread_observed_at_utc=NOW.isoformat(),home_spread_last_verified_at_utc=(NOW+timedelta(minutes=1)).isoformat())]:
            self.assertFalse(run([r])["complete"])
        for row in [prop(home_team="Green Bay Packers"),prop(commence_time=(KICK-timedelta(minutes=1)).isoformat()),
                    prop(market_key="player_rushing_yards_milestones"),prop(line=0),
                    prop(observed_at_utc=None),prop(last_update=(NOW+timedelta(minutes=1)).isoformat())]:
            self.assertFalse(run(props=[row])["complete"])
    def test_retrieval_only_primary_refused_but_market_backup_accepted(self):
        bad=game(quote_timestamp_source="retrieval",provider_timestamp_status="missing",
                 provider_updated_at_utc=None)
        self.assertFalse(run([bad])["complete"])
        bad["source_provider"]="SportsGameOdds"
        # Merely marking a mixed row backup must not launder the primary data.
        self.assertEqual(run([bad])["fresh_game_markets"],0)
        bad["home_spread_source_provider"]="SportsGameOdds"
        r=run([bad])
        self.assertEqual(r["fresh_game_markets"],1)
        self.assertFalse(r["complete"])
        pure=game(source_provider="SportsGameOdds")
        for k in ("quote_timestamp_source","provider_timestamp_status","provider_updated_at_utc"):
            pure.pop(k)
        # Real pure fallback only supports the two fields below.
        pure.pop("home_moneyline_price");pure.pop("away_moneyline_price")
        self.assertEqual(run([pure])["fresh_game_markets"],2)

    def test_partial_missing_prop_coverage(self):
        self.assertFalse(run(props=[])["complete"])
        r=run(props=[prop(),prop(OLD,market_key="player_receptions")])
        self.assertFalse(r["complete"])
        self.assertEqual(r["status"],"partial")
        self.assertEqual(r["stale_only_prop_families"],[[GAME["game_id"],"player_receptions"]])
        # A legitimate withdrawn market need not be fabricated. A mixed
        # current family remains verified but stale individual props flagged.
        r=run(props=[prop(),prop(OLD,player="Another Player")])
        self.assertTrue(r["complete"])
        self.assertEqual(r["retained_stale_prop_quotes"],1)
        self.assertFalse(run(props=[prop(),prop(line=99.5)])["complete"])
    def test_missing_prop_games_not_automatically_all_expected(self):
        second={**GAME,"game_id":"2026_16_CHI_GB","home":"GB","away":"CHI"}
        slate={**SLATE,"games":[GAME,second]}
        second_odds=game(home="GB",away="CHI",home_team="Green Bay Packers",away_team="Chicago Bears")
        r=run([game(),second_odds],slate=slate)
        self.assertTrue(r["complete"])
        self.assertEqual(r["games_without_any_props"],[second["game_id"]])
    def test_cached_monotonic_updates_and_slate_fingerprint(self):
        first=run()
        later=NOW+timedelta(minutes=10)
        r=run([game(later-timedelta(minutes=1))],[prop(later-timedelta(minutes=1),line=51.5)],now=later)
        self.assertTrue(r["complete"])
        self.assertEqual(r["slate"],first["slate"])
        changed=copy.deepcopy(SLATE);changed["games"][0]["kickoff_utc"]=(KICK+timedelta(minutes=1)).isoformat()
        self.assertNotEqual(current_slate(changed,NOW)[0],first["slate"])
        self.assertFalse(run(slate=changed)["complete"])
        self.assertFalse(run(since=NOW+timedelta(minutes=1))["complete"])
    def test_no_upcoming_or_invalid_schedule(self):
        self.assertEqual(run(slate={})["status"],"invalid_slate")
        self.assertEqual(run(slate={**SLATE,"games":[{**GAME,"kickoff_utc":OLD.isoformat()}]})["status"],"no_upcoming_games")
        self.assertFalse(run(slate={**SLATE,"games":[GAME,GAME]})["complete"])

    def test_cli_marker_revalidates_and_never_treats_empty_success_as_complete(self):
        top=Path(__file__).resolve().parents[1]
        now=datetime.now(timezone.utc)
        old=now-timedelta(minutes=5)
        kick=now+timedelta(days=2)
        game_row={**GAME,"kickoff_utc":kick.isoformat()}
        slate={**SLATE,"generated_at_utc":old.isoformat(),"games":[game_row]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"data").mkdir()
            def save(name,value):
                (root/"data"/name).write_text(json.dumps(value))
            save("live-v2.json",slate)
            output=root/"step-output"
            env={**os.environ,"PYTHONPATH":str(top),"GITHUB_OUTPUT":str(output)}
            def invoke(mode):
                output.write_text("")
                result=subprocess.run([sys.executable,"-B","-m","live.dk_daily_completion",mode],
                                      cwd=root,env=env,text=True,capture_output=True)
                self.assertEqual(result.returncode,0,result.stderr)
                return output.read_text(),result.stdout
            self.assertIn("eligible=true",invoke("prepare")[0])
            self.assertIn("complete=false",invoke("cached")[0])
            # Empty response and stale published rows do not create a marker.
            self.assertIn("complete=false",invoke("verify")[0])
            self.assertFalse((root/".daily-dk-complete").exists())
            observed=datetime.now(timezone.utc)
            g=game(commence_time=kick.isoformat(),provider_updated_at_utc=old.isoformat())
            for field in FIELDS:
                g[field+"_observed_at_utc"]=observed.isoformat()
                g[field+"_last_verified_at_utc"]=old.isoformat()
            pr=prop(commence_time=kick.isoformat(),observed_at_utc=observed.isoformat(),last_update=old.isoformat())
            save("dk-game-odds.json",{"bookmaker":"draftkings","games":[g]})
            save("dk-odds.json",{"bookmaker":"draftkings","rows":[pr]})
            self.assertIn("complete=true",invoke("verify")[0])
            self.assertTrue((root/".daily-dk-complete").exists())
            self.assertIn("complete=true",invoke("cached")[0])
            pr["observed_at_utc"]=old.isoformat()
            save("dk-odds.json",{"bookmaker":"draftkings","rows":[pr]})
            self.assertIn("complete=false",invoke("cached")[0])
            save("live-v2.json",{})
            self.assertIn("eligible=false",invoke("prepare")[0])

if __name__=="__main__":
    unittest.main()
