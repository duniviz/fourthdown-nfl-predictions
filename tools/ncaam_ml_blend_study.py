"""Research-only NCAAM Ridge/boost mix using identical chronological fits."""
import argparse
from datetime import datetime
import json
from pathlib import Path

from threadpoolctl import threadpool_limits
from college_basketball import project as mbb
from tools.ncaa_opponent_study import Inputs,load_mbb
from tools.ncaam_torvik_weight_study import eval_weight

GRID=(.3,.4,.55,.7,.8)
YEARS=(2024,2025,2026,2027)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--history-cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--as-of",default="2026-12-12T19:18:00+00:00")
    p.add_argument("--offline",action="store_true")
    a=p.parse_args(); now=datetime.fromisoformat(a.as_of)
    i=Inputs(a.history_cache,a.offline)
    games,advanced=load_mbb(i,2026)
    games.extend(mbb.current_schedule(i.fetch("schedule_2027",mbb.SCHEDULE_URL.format(season=2027)),2027))
    advanced.update(mbb.current_box_advanced(i.fetch("box_2027",mbb.TEAM_BOX_URL.format(season=2027))))
    rows=[r for r in mbb.feature_rows(games,now,advanced) if r[0].scores and r[0].date+mbb.GUARD<=now]
    folds={}; all_combos={}
    for year in YEARS:
        training=[r for r in rows if r[0].season<year]
        testing=[r for r in rows if r[0].season==year]
        fitted=mbb.fit(training)
        x=[r[1] for r in testing]
        with threadpool_limits(limits=2):
            pred={label:list(zip(*(models[j].predict(x) for models in fitted),strict=True)) for j,label in enumerate(("ridge","boost"))}
        # For shared paired grader, profiles are boost baseline and ridge candidate.
        pairs=[(r[0],b,d) for r,b,d in zip(testing,pred["boost"],pred["ridge"],strict=True)]
        all_combos[year]=pairs
        assert all(all(abs(x-y)<1e-9 for x,y in zip((.45*b[0]+.55*d[0],.45*b[1]+.55*d[1]),production))
                   for (_,b,d),production in zip(pairs,mbb.predict(fitted,testing),strict=True))
        folds[year]={"training":len(training),"held_out":len(testing),"policies":{w:eval_weight(pairs,w,control=.55) for w in GRID}}
        print(year,json.dumps(folds[year]),flush=True)
    tune=all_combos[2024]+all_combos[2025]
    results={w:eval_weight(tune,w,control=.55) for w in GRID}
    best_win=min(GRID,key=lambda w:(-(results[w]["policy_winners"]-results[w]["full_winners"])/results[w]["winner_pairs"],results[w]["margin_mae"]))
    best_total=min(GRID,key=lambda w:results[w]["total_mae"])
    a.output.write_text(json.dumps({"as_of":now.isoformat(),"base_sha256":i.digests,"policy_ridge_share":GRID,
        "tune_2024_and_2025":{"policies":results,"winner":best_win,"total_error":best_total},
        "folds":folds,"design":"One production fit per cutoff, where training seasons precede all test season rows. No betting-performance claims."},sort_keys=True,indent=2)+"\n")
    print("TUNE",best_win,best_total,flush=True)

if __name__=="__main__":main()
