import copy,unittest
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from live.publish_regular_ppp import prepare,apply,unshift,estimate,VERSION,CAP
from live.simulate import simulate_games
NOW=datetime(2026,12,21,15,tzinfo=timezone.utc)
KICK=NOW+timedelta(hours=2)
GID="2026_16_NYG_DET"
def fixture():
    schedules=[];plays=[]
    for w in range(4,17):
        t=(NOW-timedelta(days=7*(16-w))) if w<16 else KICK
        local=t.astimezone(ZoneInfo("America/New_York"));gid=f"2026_{w:02d}_NYG_DET"
        s={"season":2026,"week":w,"game_id":gid,"game_type":"REG","gameday":local.date().isoformat(),"gametime":local.strftime("%H:%M"),"home_team":"DET","away_team":"NYG","home_score":30 if w<16 else None,"away_score":24 if w<16 else None}
        schedules.append(s)
        if w<16:
            for team,opp in [("DET","NYG"),("NYG","DET")]:
                plays.extend({"game_id":gid,"posteam":team,"defteam":opp,"play_type":"pass" if i%2==0 else "run","total_home_score":30,"total_away_score":24} for i in range(60))
    g={"game_id":GID,"season":2026,"week":16,"kickoff_utc":KICK.isoformat(),"home":"DET","away":"NYG","projected_total":46.0,"projected_margin_home":4.0,"projected_home_score":25.0,"projected_away_score":21.,"predicted_winner":"DET","game_ml_shadow":{"markets":{"game_total":{"active":False,"candidate":48.}}}}
    return {"season":2026,"week":16,"generated_at_utc":NOW.isoformat(),"games":[g]},schedules,plays
class TestPPP(unittest.TestCase):
    def test_proof_and_total_only(self):
        d,s,p=fixture();self.assertEqual(prepare(d,s,p,[],NOW),1);g=d["games"][0];proof=g["regular_ppp_input"];self.assertAlmostEqual(proof["candidate_total"],54)
        self.assertAlmostEqual(proof["home_plays"],60);self.assertAlmostEqual(proof["away_plays"],60)
        old=copy.deepcopy(g);history={"games":[{**copy.deepcopy(g),"published_at_utc":NOW.isoformat()},{**copy.deepcopy(g),"published_at_utc":(NOW-timedelta(days=1)).isoformat()}]}
        self.assertEqual(apply(d,history,[],NOW,active=True),1)
        self.assertEqual(g["projected_total"],50.0);self.assertEqual(g["projected_margin_home"],old["projected_margin_home"]);self.assertEqual(g["predicted_winner"],old["predicted_winner"]);self.assertEqual(g["game_ml_shadow"],old["game_ml_shadow"])
        self.assertEqual(unshift(g),(46.,25.,21.,4.));self.assertEqual(history["games"][0]["projected_total"],50.);self.assertEqual(history["games"][1]["projected_total"],46.)
        self.assertEqual(apply(d,history,[],NOW,active=True),0)
    def test_missing_and_late_fail_closed(self):
        d,s,p=fixture();bad=[r for r in p if r["game_id"]!="2026_15_NYG_DET"];self.assertEqual(prepare(d,s,bad,[],NOW),0)
        bad=copy.deepcopy(p);bad[0]["total_home_score"]=500;self.assertEqual(prepare(d,s,bad,[],NOW),0)
        self.assertEqual(prepare(d,s,p,[{"game_id":GID,"lock_status":"official"}],NOW),0)
        self.assertEqual(prepare(d,s,p,[],KICK-timedelta(minutes=30)),0)
        self.assertEqual(prepare(d,s,p,[],NOW),1)
        self.assertEqual(apply(d,{"games":[]},[{"game_id":GID,"lock_status":"official"}],NOW,active=True),0)
        self.assertEqual(apply(d,{"games":[]},[],NOW,active=False),0)
        d["games"][0]["regular_ppp_input"]["candidate_total"]=999
        self.assertEqual(apply(d,{"games":[]},[],NOW,active=True),0)
    def test_simulated_winner_and_spread_unchanged(self):
        d,s,p=fixture();prepare(d,s,p,[],NOW);g=d["games"][0];base=copy.deepcopy(g)
        quote={"bookmaker":"draftkings","home":"DET","away":"NYG","commence_time":KICK.isoformat(),"total":46.5,"home_spread":-4.5,"updated_at_utc":NOW.isoformat()}
        apply(d,{"games":[]},[],NOW,active=True)
        a=simulate_games([base],[quote])[0]["raw_counts"];b=simulate_games([g],[quote])[0]["raw_counts"]
        self.assertEqual(a["winner"],b["winner"])
        self.assertEqual(a.get("spread"),b.get("spread"))
        self.assertGreater(b["total"]["over"],a["total"]["over"])
        g["regular_ppp_calibration"]["delta"]=100
        with self.assertRaises(ValueError):unshift(g)
    def test_lock_metadata_and_band_training(self):
        from live.game_pregame_observations import collect
        from live.game_official_pregame_locks import freeze
        from live.publish_regular_total import training
        d,s,p=fixture();prepare(d,s,p,[],NOW);apply(d,{"games":[]},[],NOW,active=True);g=d["games"][0]
        clock=KICK-timedelta(minutes=40)
        quote={"bookmaker":"draftkings","home":"DET","away":"NYG","commence_time":KICK.isoformat(),"total":46.5,"home_spread":-4.5,"updated_at_utc":clock.isoformat()}
        observation=collect([{**g,"_forecast_generated_at":NOW.isoformat()}],[quote],[],clock)
        self.assertEqual(observation[0]["regular_ppp_calibration"],g["regular_ppp_calibration"])
        frozen=freeze(d,observation,[],KICK-timedelta(minutes=30))
        self.assertEqual(frozen[0]["regular_ppp_calibration"],g["regular_ppp_calibration"])
        self.assertEqual(freeze(d,observation,frozen,KICK-timedelta(minutes=1)),frozen)
        final={**frozen[0],"home_score":30,"away_score":24}
        self.assertEqual(training(frozen,[final],2026,17)["mid"],[8.])
    def test_preview_keeps_player_inputs_at_incumbent(self):
        import tempfile,json
        from pathlib import Path
        from live.team_score_context import preview_forecast
        d,s,p=fixture();prepare(d,s,p,[],NOW);base=d["games"][0]["projected_total"];apply(d,{"games":[]},[],NOW,active=True)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for name,value in [("live-v2.json",d),("game-official-pregame-locks.json",{"records":[]}),("game-official-results.json",{"rows":[]}),("dk-game-odds.json",{"games":[]})]:
                (root/name).write_text(json.dumps(value))
            preview,_=preview_forecast(root,NOW)
            self.assertEqual(preview["games"][0]["projected_total"],base)
            self.assertEqual(d["games"][0]["projected_total"],50.)
if __name__=="__main__":unittest.main()
