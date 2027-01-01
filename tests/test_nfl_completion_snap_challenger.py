import copy
import unittest
from datetime import datetime,timedelta,timezone
import numpy as np
import pandas as pd
from tools import nfl_completion_snap_challenger as c
from tools.count_prop_lineage import count_row_hash


class CompletionSnapTest(unittest.TestCase):
    def test_lags_match_future_constructor(self):
        hist=[];teams=[]
        for week in range(1,6):
            gid=f"2025_{week:02}_KC_BUF"
            count=10+week
            hist.append({"season":2025,"week":week,"game_id":gid,"player":"pid","posteam":"KC","count":count,"yards":100+week,"complete":7+week,"offense_pct":.9,"offense_snaps":50,"share":count/30,"eff":(100+week)/count,"catchrate":(7+week)/count,"touchpersnap":count/50,"own_vol":30,"opp_vol":30})
            teams.append({"game_id":gid,"posteam":"KC","defteam":"BUF","att":30})
        x=pd.DataFrame(hist);team=pd.DataFrame(teams)
        future=c.next_features(x,team,"pid","KC","BUF")
        target={**hist[-1],"week":6,"game_id":"2025_06_KC_BUF","count":999,"yards":999,"complete":999,"share":999,"eff":999,"catchrate":999,"touchpersnap":999,"offense_pct":999,"offense_snaps":999}
        actual=c.lagged(pd.concat([x,pd.DataFrame([target])],ignore_index=True)).iloc[-1]
        np.testing.assert_allclose([future["features"][k] for k in c.FEATURES],[actual[k] for k in c.FEATURES])
        self.assertNotIn(target["game_id"],future["player_prior_games"])

    def fixture(self):
        kick=datetime(2027,1,3,18,tzinfo=timezone.utc);at=kick-timedelta(minutes=20)
        t=lambda m:(kick-timedelta(minutes=m)).isoformat()
        gid="2026_17_BUF_KC";pid="00-1234567"
        game={"game_id":gid,"home":"KC","away":"BUF","season":2026,"week":17,"kickoff_utc":kick.isoformat()}
        row={"game_id":gid,"player_id":pid,"player":"Patrick Mahomes","team":"KC","opponent":"BUF","market_key":c.MARKET,"projection":20}
        starters={"generated_at_utc":t(50),"players":[{**row,"position":"QB","starter_status":"confirmed_starter","availability_status":"active","starter_source":"ESPN","starter_source_url":"https://example.com/depth"}]}
        batch={"game_id":gid,"player_id":pid,"market":c.MARKET,"kickoff_utc":kick.isoformat(),"source_forecast_at_utc":t(55),"generated_at_utc":t(50),"published_at_utc":t(45),"source_commit":"a"*40,"count_source_sha256":count_row_hash(row),"predictions":{"ridge":20.0},"selected":{"model":"ridge","samples":50}}
        snap={**{k:v for k,v in row.items() if k!="market_key"},"market":c.MARKET,"kickoff":kick.isoformat(),"captured_at":t(55),"saved_at_utc":t(22),"dk_captured_at":t(30),"dk_provider_updated_at_utc":t(31),"dk_line":21.5,"count_source_sha256":count_row_hash(row),"count_ml_card_evidence":batch}
        odds={"bookmaker":"draftkings","rows":[{"bookmaker":"draftkings","source_provider":"ParlayAPI","player":"Patrick Mahomes","market_key":c.MARKET,"away_team":"BUF","home_team":"KC","commence_time":kick.isoformat(),"observed_at_utc":t(30),"last_update":t(31),"line":21.5}]}
        model={"trained_through_season":2025,"training_rows":2000,"models":{"form":{"features":c.FORM,"coefficients":[0]*len(c.FORM),"intercept":15},"extended":{"features":c.FEATURES,"coefficients":[0]*len(c.FEATURES),"intercept":24}}}
        artifact={"version":c.VERSION,"research_only":True,"season":2026,"week":17,"history_cutoff":{"season":2026,"strictly_before_week":17},"generated_at":t(90),"model":model,"sources":{"snap_counts":"hash"},"source_commit":"b"*40,
            "rows":[{"game_id":gid,"player_id":pid,"market":c.MARKET,"team":"KC","opponent":"BUF","kickoff":kick.isoformat(),"features":{f:1.0 for f in c.FEATURES},"player_prior_games":["2026_16_BUF_KC"]}]}
        artifact["artifact_sha256"]=c.digest(artifact)
        return [[],[snap],{"games":[game]},starters,{"generated_at_utc":t(55),"players":[row]},odds,artifact,at,"c"*40]

    def test_freeze_requires_exact_active_and_line(self):
        a=self.fixture()
        result=c.freeze(*a,verify_batch=lambda _:True)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["candidate"],22)
        self.assertEqual(result[0]["incumbent"],20)
        self.assertEqual(result[0]["line"],21.5)
        a[0]=result
        self.assertEqual(c.freeze(*a,verify_batch=lambda _:True),result)
        for change in ("unconfirmed","wrong_line","bad_digest","late","bad_batch","stale","fallback"):
            a=self.fixture();verify=lambda _:True
            if change=="unconfirmed":a[3]["players"][0]["availability_status"]="unconfirmed"
            if change=="wrong_line":a[5]["rows"][0]["line"]=22.5
            if change=="bad_digest":a[6]["rows"][0]["features"]["count5"]=44
            if change=="late":a[7]+=timedelta(minutes=20)
            if change=="bad_batch":verify=lambda _:False
            if change=="fallback":a[5]["rows"][0]["source_provider"]="SportsGameOdds"
            if change=="stale":a[1][0]["dk_provider_updated_at_utc"]="2026-12-31T00:00:00+00:00"
            self.assertEqual(c.freeze(*a,verify_batch=verify),[],change)

    def test_grade_does_not_rewrite_and_excludes_mismatch(self):
        row=c.freeze(*self.fixture(),verify_batch=lambda _:True)[0]
        at=c.stamp(row["kickoff"])+timedelta(hours=6)
        actual={"game_id":row["game_id"],"player_id":row["player_id"],"player":row["player"],"team":row["team"],"stat_key":"completions","projection":row["regular"],"dk_line":row["line"],"actual":24}
        final={"game_id":row["game_id"],"home_score":27,"away_score":24}
        self.assertEqual(c.grade([row],[{**actual,"dk_line":99}],[final],at),[row])
        g=c.grade([row],[actual],[final],at)
        self.assertEqual(g[0]["grade"]["incumbent_result"],"miss")
        self.assertEqual(g[0]["grade"]["candidate_result"],"hit")
        self.assertEqual(c.grade(g,[{**actual,"actual":0}],[final],at),g)
        self.assertEqual(c.summarize(g)["paired"],1)

if __name__=="__main__":unittest.main()
