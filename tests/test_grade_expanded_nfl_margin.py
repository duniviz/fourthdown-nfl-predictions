import unittest
from copy import deepcopy
from research.grade_expanded_nfl_margin import grade
D="2026-12-27T"
K=D+"18:00:00Z"; F=D+"16:00:00Z"; C=D+"17:30:00Z"; G=D+"16:10:00Z"; A=D+"16:20:00Z"
I={"game_id":"2026_16_A_H","home":"H","away":"A","kickoff_utc":K}
L={**I,"season":2026,"week":16,"lock_status":"official","source":"DraftKings",
   "forecast_at_utc":F,"captured_at_utc":C,"lock_cutoff_utc":C,"dk_at_utc":D+"17:20:00Z",
   "dk_home_spread_updated_at_utc":D+"17:19:00Z","dk_home_spread_observed_at_utc":D+"17:20:00Z",
   "dk_home_spread":-3,"projected_margin_home":4,
   "game_ml_shadow":{"markets":{"game_margin_home":{"candidate":2}}},
   "game_ml_card_evidence":{"game_margin_home":{"game_id":I["game_id"],"player_id":"GAME",
    "market":"game_margin_home","kickoff_utc":K,"source_forecast_at_utc":F,"generated_at_utc":G,
    "published_at_utc":A,"source_commit":"0"*40,"selected":{"model":"ridge","samples":10},
    "predictions":{"current":2,"ridge":5}}}}
R={**I,"season":2026,"week":16,"home_score":27,"away_score":20,"lock_status":"official",
   **{k:L[k] for k in ("lock_cutoff_utc","forecast_at_utc","dk_at_utc","dk_home_spread","projected_margin_home")}}
P={**I,"forecast_at_utc":G,"projected_margin_home":6,"pbp_prior_coverage":1,"training_rows":123}
DOC={"schema_version":1,"status":"verified_future_slate","model":"research_efficiency_ridge_v1",
     "minimum_lead_minutes":30,"target_season":2026,"target_week":16,"source_commit":"1"*40,
     "source_forecast_at_utc":F,"generated_at_utc":G,"games":[P]}
def calc(artifacts=None,locks=None,results=None):
    return grade(artifacts if artifacts is not None else [(deepcopy(DOC),A)],
                 {"records":locks if locks is not None else [deepcopy(L)]},
                 {"source":"timestamped pregame game forecast locks","generated_at_utc":D+"22:00:00Z",
                  "rows":results if results is not None else [deepcopy(R)]})
class Tests(unittest.TestCase):
    def test_valid(self):
        s=calc()["three_way_same_rows"]; self.assertEqual(s["matched_rows"],1)
        self.assertEqual(s["mae"],{"regular":3,"ml":2,"expanded":1})
        self.assertEqual(s["ats"]["models"]["expanded"],{"hits":1,"misses":0})
    def test_late_publication_even_early_generation(self):
        self.assertEqual(calc([(DOC,D+"17:40:00Z")])["three_way_same_rows"]["matched_rows"],0)
        changed=deepcopy(L);changed["captured_at_utc"]=D+"16:15:00Z"
        # Quote also precedes capture, but artifact did not exist when capture happened.
        changed["dk_home_spread_updated_at_utc"]=D+"16:12:00Z"
        changed["dk_home_spread_observed_at_utc"]=D+"16:13:00Z"
        self.assertEqual(calc(locks=[changed])["three_way_same_rows"]["matched_rows"],0)
    def test_mismatches_and_late_quote(self):
        for field,val in [("home","wrong"),("kickoff_utc",D+"19:00:00Z")]:
            d=deepcopy(DOC);d["games"][0][field]=val
            self.assertEqual(calc([(d,A)])["three_way_same_rows"]["matched_rows"],0)
        r=deepcopy(R);r["dk_home_spread"]=-4
        self.assertEqual(calc(results=[r])["three_way_same_rows"]["matched_rows"],0)
        l=deepcopy(L);l["dk_home_spread_observed_at_utc"]=D+"17:31:00Z"
        self.assertEqual(calc(locks=[l])["three_way_same_rows"]["matched_rows"],0)
    def test_duplicate_artifacts_and_conflicts(self):
        self.assertEqual(calc([(DOC,A),(DOC,A)])["three_way_same_rows"]["matched_rows"],1)
        d=deepcopy(DOC);d["games"][0]["projected_margin_home"]=8
        self.assertEqual(calc([(DOC,A),(d,A)])["three_way_same_rows"]["matched_rows"],0)
        d=deepcopy(DOC);d["games"].append({**P,"projected_margin_home":8})
        self.assertEqual(calc([(d,A)])["three_way_same_rows"]["matched_rows"],0)
        l=deepcopy(L);l["projected_margin_home"]=5
        self.assertEqual(calc(locks=[L,l])["three_way_same_rows"]["matched_rows"],0)
    def test_latest_qualified_not_late(self):
        d=deepcopy(DOC);d["generated_at_utc"]=D+"16:25:00Z"
        d["games"][0].update(forecast_at_utc=D+"16:25:00Z",projected_margin_home=9)
        self.assertEqual(calc([(DOC,A),(d,D+"16:30:00Z")])["rows"][0]["expanded"],9)
        self.assertEqual(calc([(DOC,A),(d,D+"17:45:00Z")])["rows"][0]["expanded"],6)
    def test_push_no_pick_and_missing_ml(self):
        r={**R,"home_score":23}
        s=calc(results=[r])["three_way_same_rows"]
        self.assertEqual(s["ats"]["samples"],0);self.assertEqual(s["ats"]["tie_or_push"],1)
        d=deepcopy(DOC);d["games"][0]["projected_margin_home"]=3
        self.assertEqual(calc([(d,A)])["three_way_same_rows"]["ats"]["no_pick"],1)
        r={**R,"home_score":20}
        self.assertEqual(calc(results=[r])["three_way_same_rows"]["winner"]["tie_or_push"],1)
        l=deepcopy(L);l["game_ml_card_evidence"]["game_margin_home"]["published_at_utc"]=D+"17:40:00Z"
        s=calc(locks=[l]);self.assertEqual(s["three_way_same_rows"]["matched_rows"],0)
        self.assertEqual(s["separate_report_only_ml_unavailable"]["matched_rows"],1)
if __name__=="__main__":unittest.main()
