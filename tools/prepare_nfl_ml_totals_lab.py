"""Weekly prior-game refit for the separate advanced research candidates. No provider odds calls."""
import argparse, hashlib, json, math, tempfile, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd
import numpy as np
from tools.nfl_ml_totals_features import load_inputs,build_features,fit,score_x,prob_x
from tools.nfl_ml_totals_lab import clock
ROOT="https://github.com/nflverse/nflverse-data/releases/download/"
OUTPUT=Path("lab/data/nfl-ml-totals-prepared.json")
def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def download(path,season):
    path.mkdir(parents=True,exist_ok=True)
    csv=path/"games.csv";urllib.request.urlretrieve(ROOT+"schedules/games.csv",csv)
    s=pd.read_csv(csv,low_memory=False);s.to_parquet(path/"schedule.parquet",index=False)
    seasons=range(2020,season+1)
    for y in seasons:
        f=path/f"pbp-{y}.parquet"
        if y==season or not f.exists():urllib.request.urlretrieve(ROOT+f"pbp/play_by_play_{y}.parquet",f)
    return {"schedule_sha256":sha(csv),**{f"pbp_{y}_sha256":sha(path/f"pbp-{y}.parquet") for y in seasons}}
def prepare(path,now,source):
    s,lookup=load_inputs(path,pd.Timestamp(now));rows=build_features(s,lookup)
    if rows.empty:return []
    upcoming=rows[(rows.kickoff>now)&(rows.kickoff<=now+timedelta(days=9))&rows.actual.isna()]
    prepared=[]
    for (y,w),group in upcoming.groupby(["season","week"]):
        # Prior-only even if games from the target week have already ended.
        prior=rows[((rows.season<y)|((rows.season==y)&(rows.week<w)))&(rows.season>=2021)&rows.actual.notna()]
        try:reg,clf=fit(rows,y,w)
        except ValueError:continue
        totals=group.base+reg.predict(score_x(group))
        # The affine logistic transform of line is obtained analytically from
        # decision_function at line zero and one; no future market value used.
        zero=clf.decision_function(prob_x(group,0.0));one=clf.decision_function(prob_x(group,1.0))
        for i,g in enumerate(group.itertuples()):
            vals=[float(totals.iloc[i]),float(zero[i]),float(one[i]-zero[i])]
            if not all(math.isfinite(v) for v in vals) or not 0<vals[0]<100:continue
            prepared.append(dict(game_id=g.game_id,home=g.home,away=g.away,kickoff_utc=g.kickoff.isoformat(),season=int(y),week=int(w),
                generated_at_utc=now.isoformat(),trained_before=[int(y),int(w)],training_games=len(prior),
                model_total=vals[0],ou_intercept=vals[1],ou_line_coefficient=vals[2],source=source))
    return prepared
def main():
    p=argparse.ArgumentParser();p.add_argument("--work-dir",type=Path,required=True);p.add_argument("--cached",action="store_true");args=p.parse_args()
    now=clock()
    # Skip off-season, and do not overwrite a valid pending artifact on failure.
    if now.month not in (8,9,10,11,12,1):print("Outside regular-season research window");return
    season=now.year-1 if now.month==1 else now.year
    source=({"schedule_sha256":sha(args.work_dir/"schedule.parquet")} if args.cached else download(args.work_dir,season))
    rows=prepare(args.work_dir,now,source)
    if not rows:
        print("No eligible regular-season games; preserve previous prepared evidence")
        return
    OUTPUT.write_text(json.dumps({"version":"nfl-advanced-totals-v1","research_only":True,"automatic_promotion":False,
       "games":rows},indent=2,allow_nan=False)+"\n")
    print("Prepared",len(rows),"prior-only upcoming research forecasts")
if __name__=="__main__":main()
