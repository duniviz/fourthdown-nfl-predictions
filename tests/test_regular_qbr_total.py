import copy,json,os,tempfile,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
from live.publish_regular_qbr import prepare,apply,unshift,VERSION,load_weights
from live.qbr_total_inference import SCHEMA,BASE_NAMES,QBR_NAMES
from live.publish_regular_total import training
from live.team_score_context import preview_forecast
from live.simulate import simulate_games

NOW=datetime(2026,9,27,15,tzinfo=timezone.utc)
KICK=NOW+timedelta(hours=3)
GID="2026_04_B_A"
HOME,AWAY="A","B"
def schedule(i,final=True):
    kick=NOW-timedelta(days=7*(4-i)) if final else KICK
    return {"game_id":f"2026_{i:02d}_B_A","season":2026,"week":i,"game_type":"REG",
            "gameday":kick.date().isoformat(),"gametime":(kick-timedelta(hours=4)).strftime("%H:%M"),
            "home_team":HOME,"away_team":AWAY,"home_score":21 if final else None,
            "away_score":24 if final else None,"espn":str(100+i)}
def rows(s):
    ps,qs=[],[]
    for t,o,pid in ((HOME,AWAY,"00-1"),(AWAY,HOME,"00-2")):
        for typ in ("pass","run"):
            ps.append({"game_id":s["game_id"],"posteam":t,"defteam":o,"play_type":typ,"epa":.4,"success":.8,
                       "cpoe":2.0,"yardline_100":10,"passer_player_id":pid,"rusher_player_id":pid,
                       "total_home_score":s["home_score"],"total_away_score":s["away_score"]})
        qs.append({"nflverse_game_id":s["game_id"],"game_id":s["espn"],"season":2026,
                   "season_type":"Regular","week_num":s["week"],"team_abb":t,"opp_abb":o,"gsis_id":pid,
                   "qualified":True,"qb_plays":25,"qbr_total":65.,"qbr_raw":60.,"pts_added":3.})
    return ps,qs
def raw():
    return {"generated_at_utc":NOW.isoformat(),"season":2026,"week":4,
      "games":[{"game_id":GID,"home":HOME,"away":AWAY,"season":2026,"week":4,
                "kickoff_utc":KICK.isoformat(),"projected_total":44.,"projected_home_score":23.,
                "projected_away_score":21.,"projected_margin_home":2.,"predicted_winner":HOME,
                "game_ml_shadow":{"markets":{"game_total":{"active":False,"candidate":45.}}}}]}
def artifact(root):
    d={"schema":SCHEMA,"target_season":2026,"trained_through_season":2025,"training_rows":1000,
      "feature_names":["week"]+[f"{t}_{k}" for t in ("home","away") for k in BASE_NAMES]+[f"{t}_{k}" for t in ("home","away") for k in QBR_NAMES],
      "models":{k:{"mean":[0.]*n,"scale":[1.]*n,"coefs":[0.]*n,"intercept":c} for k,n,c in (("base",27,44.),("qbr",45,50.))}}
    f=root/"artifact.json";f.write_text(json.dumps(d));return f
def prepared(root,data=None):
    data=data or raw();ss=[schedule(i) for i in range(1,4)]+[schedule(4,False)];ps=[];qs=[]
    for s in ss[:3]:
        p,q=rows(s);ps.extend(p);qs.extend(q)
    path=artifact(root)
    assert prepare(data,ss,ps,qs,[],NOW+timedelta(seconds=30),path=path)==1
    return data,path,ss,ps,qs

class QBRTests(unittest.TestCase):
    def test_overlay_rollback_lock_and_integrity(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);d,w,*_=prepared(root);old=copy.deepcopy(d)
            # A frozen game or one inside current T30 cutoff never changes.
            self.assertEqual(apply(d,{"games":[]},[{"game_id":GID,"lock_status":"official"}],NOW+timedelta(minutes=1),path=w),0)
            self.assertEqual(d,old)
            self.assertEqual(apply(d,{"games":[]},[],NOW+timedelta(minutes=1),path=w,active=False),0)
            self.assertEqual(apply(d,{"games":[]},[],KICK-timedelta(minutes=15),path=w),0)
            for key,val in (("artifact_sha256","bad"),("game_id","other"),("source_checked_at_utc",(NOW+timedelta(hours=2)).isoformat()),("feature_vector",[0]*44),("delta",3.)):
                bad=copy.deepcopy(old);bad["games"][0]["regular_qbr_input"][key]=val
                self.assertEqual(apply(bad,{"games":[]},[],NOW+timedelta(minutes=1),path=w),0,key)
            future=copy.deepcopy(old);future["season"]=2027
            self.assertEqual(apply(future,{"games":[]},[],NOW+timedelta(minutes=1),path=w),0)
            # Only this generation's baseline row is updated.
            prev={**copy.deepcopy(d["games"][0]),"published_at_utc":(NOW-timedelta(days=1)).isoformat()}
            same={**copy.deepcopy(d["games"][0]),"published_at_utc":NOW.isoformat()}
            hist={"games":[prev,same]};before=copy.deepcopy(prev)
            self.assertEqual(apply(d,hist,[],NOW+timedelta(minutes=1),path=w),1)
            g=d["games"][0];self.assertEqual((g["projected_total"],g["projected_home_score"],g["projected_away_score"]),(48.,25.,23.))
            self.assertEqual(g["projected_margin_home"],2.);self.assertEqual(g["game_ml_shadow"],old["games"][0]["game_ml_shadow"])
            self.assertEqual(hist["games"][0],before);self.assertEqual(hist["games"][1]["projected_total"],48.)
            self.assertEqual(apply(d,hist,[],NOW+timedelta(minutes=2),path=w),0)
            self.assertEqual(unshift(g),(44.,23.,21.,4.))
    def test_missing_latest_qualified_and_target_week_abstain(self):
        with tempfile.TemporaryDirectory() as td:
            d,w,ss,ps,qs=prepared(Path(td));d=raw()
            for q in qs:
                if q["nflverse_game_id"]=="2026_03_B_A" and q["team_abb"]==HOME:q["qualified"]=False
            # Same-week target QBR cannot replace the missing prior qualified row.
            p,q=rows({**ss[-1],"home_score":55,"away_score":0});ps.extend(p);qs.extend(q)
            self.assertEqual(prepare(d,ss,ps,qs,[],NOW+timedelta(seconds=30),path=w),0)
            self.assertNotIn("regular_qbr_input",d["games"][0])
    def test_simulation_combined_band_and_qbr_preserves_winner_ats(self):
        with tempfile.TemporaryDirectory() as td:
            d,w,*_=prepared(Path(td));g=d["games"][0]
            # Band center +/- common shift already approved.
            band={"version":"regular-total-band-v1","base_home_score":23.,"base_away_score":21.,"base_total":44.,"delta":2.}
            g.update(projected_home_score=24.,projected_away_score=22.,projected_total=46.,regular_total_calibration=band)
            incumbent=copy.deepcopy(g)
            self.assertEqual(apply(d,{"games":[]},[],NOW+timedelta(minutes=1),path=w),1)
            quote={"bookmaker":"draftkings","home":HOME,"away":AWAY,"commence_time":KICK.isoformat(),"total":46.5,"home_spread":-1.5,"updated_at_utc":NOW.isoformat()}
            original=simulate_games([incumbent],[quote])[0];updated=simulate_games([g],[quote])[0]
            for key in ("winner","spread"):self.assertEqual(original["raw_counts"][key],updated["raw_counts"][key])
            self.assertGreater(updated["raw_counts"]["total"]["over"],original["raw_counts"]["total"]["over"])
            self.assertEqual(unshift(g),(46.,24.,22.,4.))
    def test_band_training_strips_qbr_before_old_band(self):
        with tempfile.TemporaryDirectory() as td:
            d,w,*_=prepared(Path(td));g=d["games"][0]
            g.update(projected_home_score=24.,projected_away_score=22.,projected_total=46.,regular_total_calibration={"version":"regular-total-band-v1","base_home_score":23.,"base_away_score":21.,"base_total":44.,"delta":2.})
            apply(d,{"games":[]},[],NOW+timedelta(minutes=1),path=w)
            g.update(lock_status="official",dk_total=44.5,forecast_at_utc=NOW.isoformat(),dk_at_utc=NOW.isoformat())
            final={**g,"home_score":25,"away_score":25}
            self.assertEqual(training([g],[final],2026,5)["mid"],[6.])
            wrong=copy.deepcopy(g);wrong["regular_qbr_calibration"]["base_total"]=99.
            self.assertEqual(training([wrong],[final],2026,5)["mid"],[])
    def test_qbr_receipt_frozen_in_exact_observation(self):
        from live.game_pregame_observations import collect
        from live.game_official_pregame_locks import freeze
        with tempfile.TemporaryDirectory() as td:
            d,w,ss,ps,qs=prepared(Path(td));d=raw();forecast=KICK-timedelta(minutes=50)
            d["generated_at_utc"]=forecast.isoformat()
            self.assertEqual(prepare(d,ss,ps,qs,[],forecast+timedelta(seconds=30),path=w),1)
            self.assertEqual(apply(d,{"games":[]},[],forecast+timedelta(minutes=1),path=w),1)
            g=d["games"][0];clock=KICK-timedelta(minutes=40)
            quote={"bookmaker":"draftkings","home":HOME,"away":AWAY,"commence_time":KICK.isoformat(),
                "total":46.5,"home_spread":-1.5,"updated_at_utc":clock.isoformat()}
            observation=collect([{**g,"_forecast_generated_at":forecast.isoformat()}],[quote],[],clock)
            self.assertEqual(observation[0]["regular_qbr_calibration"],g["regular_qbr_calibration"])
            frozen=freeze(d,observation,[],KICK-timedelta(minutes=30))
            self.assertEqual(frozen[0]["regular_qbr_calibration"],g["regular_qbr_calibration"])
            self.assertEqual(freeze(d,observation,frozen,KICK-timedelta(minutes=1)),frozen)
    def test_preview_and_publish_identical(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);d,w,*_=prepared(root)
            (root/"live-v2.json").write_text(json.dumps(d));(root/"game-official-pregame-locks.json").write_text('{"records":[]}')
            (root/"game-official-results.json").write_text('{"rows":[]}');(root/"dk-game-odds.json").write_text('{"games":[]}')
            with patch("live.publish_regular_qbr.WEIGHTS",w),patch.dict(os.environ,{"FOURTHDOWN_REGULAR_MARGIN_WEIGHTING":"off","FOURTHDOWN_REGULAR_TOTAL_CALIBRATION":"off","FOURTHDOWN_REGULAR_QBR_TOTAL":"on"}):
                preview,_=preview_forecast(root,NOW+timedelta(minutes=1));apply(d,{"games":[]},[],NOW+timedelta(minutes=1))
            self.assertEqual(preview,d)
if __name__=="__main__":unittest.main()
