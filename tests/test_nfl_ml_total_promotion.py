import unittest
from unittest.mock import patch
from datetime import datetime,timedelta,timezone
from pathlib import Path
from tools.nfl_ml_total_promotion import evaluate,VERSION
from tools.ml_recent_baselines import choose,override,SEED
from research.nfl_recent_total_bias import calculate
from tools.yard_prop_lineage import identity,yard_pair
NOW=datetime(2027,1,5,18,tzinfo=timezone.utc)
class Tests(unittest.TestCase):
    def test_weak_or_incomplete_sample_does_not_promote(self):
        x=evaluate({},(2026,18),[],[],[],NOW,True)
        self.assertEqual(x["method"],"combined_scoring");self.assertFalse(x["promoted"])
        self.assertEqual(evaluate(x,(2026,18),[],[],[],NOW,True),x)
    def test_recent_policy_requires_real_matched_later_games(self):
        records=[];locks=[];finals=[]
        for i in range(24):
            w=15 if i<12 else 16;gid=f"2026_{w}_A{i}_B{i}"
            kick=NOW-timedelta(days=10 if w==15 else 4)
            row={"game_id":gid,"season":2026,"week":w,"kickoff_utc":kick.isoformat(),"frozen_at":(kick-timedelta(minutes=20)).isoformat(),
                "graded_at":(kick+timedelta(hours=8)).isoformat(),"lock_sha256":"exact","actual":38,"line":45.5,"ml":47,
                "candidates":{"combined_scoring":{"total":47.},"points_per_play":{"total":43.}},
                "live_selected_method":"combined_scoring","live_selected_ml":47.}
            records.append(row);locks.append({"game_id":gid});finals.append({"game_id":gid})
        with patch("tools.nfl_ml_total_promotion.signature",return_value="exact"),patch("tools.nfl_ml_total_promotion.final_total",return_value=38):
            draft=evaluate({},(2026,17),records,locks,finals,NOW,False)
            self.assertFalse(draft["promoted"])
            next_week=evaluate({},(2026,17),records,locks,finals,NOW,True)
            self.assertEqual(next_week["method"],"points_per_play")
            self.assertTrue(next_week["promoted"])
            self.assertEqual(next_week["direct_probability"],"lab_only")
            for r in records:r["week"]=17
            self.assertFalse(evaluate({},(2026,17),records,locks,finals,NOW,True)["promoted"])
    def test_recent_bias_direction_and_cap(self):
        pairs=[(f"2026_{15 if i<8 else 16}_A{i}_B{i}",50,35) for i in range(16)]
        self.assertLess(calculate(pairs,(2026,17),50),50)
        self.assertGreaterEqual(calculate(pairs,(2026,17),50),46)
        self.assertIsNone(calculate(pairs[:3],(2026,17),50))
    def test_seed_and_recent_raw_baselines(self):
        output=override({},(2026,17),{},Path("/not-used"),NOW)
        for m,(model,*_) in SEED.items():self.assertEqual(output[m]["model"],model)
        rows=[(14+i//20,40.,45.5,{"ridge":49.,"gradient_boosting":42.},49.) for i in range(60)]
        self.assertEqual(choose(rows,"player_rush_attempts",(2026,17),"ridge")[0],"gradient_boosting")
        self.assertIsNone(choose(rows[:20],"player_rush_attempts",(2026,17),"ridge"))
    def test_yard_proof_requires_publication(self):
        kick=NOW+timedelta(hours=2);fore=NOW-timedelta(minutes=10);saved=NOW
        p={"game_id":"2026_17_BAL_CIN","player_id":"p","team":"BAL","opponent":"CIN","stat_key":"passing_yards","player_ml_shadow":{"candidate":220.}}
        h=identity(p,fore.isoformat())
        row={**p,"market":"player_pass_yds","yard_source_sha256":h,"yard_ml_current":220.,"captured_at":fore.isoformat(),"saved_at_utc":saved.isoformat(),"kickoff":kick.isoformat()}
        b=dict(game_id=p["game_id"],player_id="p",market="passing_yards",yard_source_sha256=h,
            source_forecast_at_utc=fore.isoformat(),generated_at_utc=fore.isoformat(),published_at_utc=saved.isoformat(),source_commit="a"*40,
            kickoff_utc=kick.isoformat(),predictions={"current":220.,"ridge":225.0},selected={"model":"ridge","samples":100})
        self.assertEqual(yard_pair(row,b),(225.0,"ridge"))
        self.assertIsNone(yard_pair(row,{**b,"published_at_utc":kick.isoformat()}))
        self.assertIsNone(yard_pair(row,{**b,"yard_source_sha256":"b"*64}))
if __name__=="__main__":unittest.main()
