import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location("review",Path(__file__).resolve().parents[1]/"scripts/review_win_probability_lab.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def fixture(i,week,actual):
    game=f"2026_{week}_{i}"
    early="2026-09-01T10:00:00Z";kick="2026-09-02T10:00:00Z"
    win={"home":6000,"away":3700,"push":300}
    r={"game_id":game,"season":2026,"week":week,"source":"DraftKings","lock_status":"official",
       "forecast_at_utc":early,"captured_at_utc":early,"kickoff_utc":kick,
       "dk_home_spread":-3,"dk_home_spread_updated_at_utc":early,"dk_home_spread_observed_at_utc":early,
       "pregame_simulation":{"draws":10000,"saved_at":early,"forecast_at":early,"models":{"regular":{"winner":win},"ml":{"winner":win}}}}
    return r,{"game_id":game,"evidence_source":"official_lock","actual":actual}
def test_order_and_guards():
    pairs=[fixture(i,1,1 if i%3 else -1) for i in range(14)]+[fixture(20,2,1),fixture(21,2,-1),fixture(22,2,0)]
    locks={"records":[r for r,g in pairs]}
    report={"weeks":[{"markets":[{"market":"game_margin_home","details":[g for r,g in pairs]}]}]}
    out=m.build(locks,report)
    assert out["paired_frozen_decisions"]==16
    first=out["walk_forward"][0]
    assert first["week"]==2 and first["prior_games"]==14
    assert first["evaluations"]["regular"]["raw"]["games"]==2
    before=first["evaluations"]["regular"]["temperature_scale"]
    report["weeks"][0]["markets"][0]["details"][14]["actual"]=-1
    assert m.build(locks,report)["walk_forward"][0]["evaluations"]["regular"]["temperature_scale"]==before
    locks["records"][14]["pregame_simulation"]["saved_at"]=locks["records"][14]["kickoff_utc"]
    assert m.build(locks,report)["paired_frozen_decisions"]==15
    locks["records"].append(locks["records"][0])
    assert m.build(locks,report)["paired_frozen_decisions"]==14
if __name__=="__main__":
    test_order_and_guards();print("Win probability research replay guards passed.")
