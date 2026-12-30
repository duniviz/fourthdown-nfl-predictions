import copy, unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from tools.nfl_ml_totals_lab import (verified_lock,freeze,grade,prior_pairs,signature,summary,bounded,miss_correction,classifier,START)
from tools.nfl_ml_totals_features import prob_x,score_x,FEATURES
import pandas as pd
import numpy as np

def lock(kick=None,week=17,gid="2026_17_BAL_CIN"):
    kick=kick or datetime(2027,1,1,1,15,tzinfo=timezone.utc)
    fore=kick-timedelta(minutes=100);cap=kick-timedelta(minutes=30)
    quote=kick-timedelta(minutes=40);gen=fore+timedelta(minutes=1);pub=gen+timedelta(minutes=1)
    row=dict(game_id=gid,season=2026,week=week,home="CIN",away="BAL",kickoff_utc=kick.isoformat(),
         forecast_at_utc=fore.isoformat(),captured_at_utc=cap.isoformat(),dk_at_utc=quote.isoformat(),dk_total=47.5,
         dk_total_updated_at_utc=quote.isoformat(),dk_total_observed_at_utc=quote.isoformat(),source="DraftKings",lock_status="official")
    row["game_ml_card_evidence"]={}
    for market,value in [("game_margin_home",2),("game_total",48.25)]:
        row["game_ml_card_evidence"][market]=dict(game_id=gid,player_id="GAME",market=market,
            predictions={"ridge":value},selected={"model":"ridge","samples":10},generated_at_utc=gen.isoformat(),
            published_at_utc=pub.isoformat(),source_forecast_at_utc=fore.isoformat(),kickoff_utc=kick.isoformat(),source_commit="f"*40)
    return row

def final(row,points=43):
    return {**row,"home_score":points-20,"away_score":20}

class LabTests(unittest.TestCase):
    def test_strict_receipt(self):
        row=lock();self.assertEqual(verified_lock(row)["candidate"],48.25)
        for k,v in [("lock_status","early_pregame"),("source","SportsGameOdds"),("dk_total_updated_at_utc",None),("dk_total_observed_at_utc",None),("dk_total",None)]:
            self.assertIsNone(verified_lock({**row,k:v}))
        bad=copy.deepcopy(row);bad["game_ml_card_evidence"]["game_total"]["published_at_utc"]=row["kickoff_utc"]
        self.assertIsNone(verified_lock(bad))
    def test_freeze_grade_and_no_backfill(self):
        row=lock();kick=datetime.fromisoformat(row["kickoff_utc"]);now=kick-timedelta(minutes=20)
        with patch("tools.nfl_ml_totals_lab.ppp",return_value=44):
            rec=freeze([], [row],[],{},now,"test")
            self.assertEqual(rec[0]["candidates"]["points_per_play"]["total"],46.13)
            self.assertEqual(freeze(rec,[row],[],{},now,"later"),rec)
            self.assertEqual(freeze([],[row],[],{},kick,"late"),[])
            self.assertEqual(freeze([],[row,row],[],{},now,"duplicate"),[])
            self.assertEqual(freeze([],[row],[],{},kick-timedelta(minutes=2),"late"),[])
        self.assertEqual(grade(rec,[{**row,"dk_total":49}],[final(row)],kick+timedelta(hours=6)),rec)
        self.assertEqual(grade(rec,[row],[final(row)],kick+timedelta(hours=4)),rec)
        scored=grade(rec,[row],[final(row)],kick+timedelta(hours=6))
        s=summary(scored)["points_per_play"]
        self.assertEqual((s["paired_decisions"],s["ml_hits"],s["candidate_hits"]),(1,0,1))
        self.assertEqual(grade(scored,[row],[final(row,60)],kick+timedelta(hours=8)),scored)
    def test_prior_cutoff_and_learned_classifier(self):
        row=lock();now=datetime.fromisoformat(row["kickoff_utc"])
        hist=lock(now-timedelta(days=7),16,"2026_16_BAL_CIN")
        same=lock(now-timedelta(days=1),17,"2026_17_TB_NYJ")
        self.assertEqual(len(prior_pairs([hist,same],[final(hist),final(same)],(2026,17),now)),1)
        pairs=[(47.5,48.0,40.0 if i%2 else 54.0,str(i)) for i in range(50)]
        self.assertIsNotNone(classifier(pairs,47.5,48.0))
        self.assertIsNone(classifier(pairs[:10],47.5,48))
        self.assertEqual(miss_correction([(47.,48.,40.,str(i)) for i in range(10)],47,48),45.33)
    def test_advanced_prepared_identity_and_probability(self):
        row=lock();kick=datetime.fromisoformat(row["kickoff_utc"]);now=kick-timedelta(minutes=20)
        adv={k:row[k] for k in ("game_id","home","away","season","week","kickoff_utc")}
        adv.update(generated_at_utc=(kick-timedelta(hours=4)).isoformat(),published_at_utc=(kick-timedelta(hours=3)).isoformat(),trained_before=[2026,17],training_games=400,
                   model_total=44.,ou_intercept=3.,ou_line_coefficient=-.1)
        rec=freeze([], [row],[],{row["game_id"]:adv},now,"test")
        self.assertIn("advanced_ou",rec[0]["candidates"])
        self.assertLess(rec[0]["candidates"]["advanced_ou"]["over_probability"],.5)
        for k,v in [("trained_before",[2026,18]),("generated_at_utc",now.isoformat()),("published_at_utc",now.isoformat()),("home","BUF")]:
            self.assertEqual(freeze([], [row],[],{row["game_id"]:{**adv,k:v}},now,"test"),[])
    def test_probability_features_line_independent_score(self):
        g=pd.DataFrame([{**{k:1. for k in FEATURES},"line":48.}])
        self.assertTrue(score_x(g).equals(score_x(g.assign(line=30))))
        self.assertEqual(prob_x(g,50).score_gap.iloc[0],-49)
    def test_probability_summary_pushes_and_missing_reference(self):
        rows=[{"game_id":"A","ml":47,"line":48,"actual":45,"candidates":{"direct_ou":{"over_probability":.4}}},
              {"game_id":"B","ml":49,"line":48,"actual":48,"candidates":{"direct_ou":{"over_probability":.6}}}]
        x=summary(rows)["direct_ou"];self.assertEqual((x["pushes"],x["paired_decisions"],x["candidate_hits"],x["paired_probabilities"]),(1,1,1,0))
if __name__=="__main__":unittest.main()
