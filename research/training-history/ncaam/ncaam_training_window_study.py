"""Evaluate NCAA men's basketball ML training windows without changing live forecasts."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from statistics import mean

from college_basketball import project as mbb
from tools.ncaa_opponent_study import Inputs, load_mbb

HOLDOUTS=(2023,2024,2025,2026,2027)
WINDOWS=("full_1985","box_2003","recent_2014","rolling_six","rolling_five","rolling_ten")


def training_rows(rows, year, policy):
    lower={"full_1985":1985,"box_2003":2003,"recent_2014":2014,"rolling_six":year-6,"rolling_five":year-5,"rolling_ten":year-10}[policy]
    return [row for row in rows if lower<=row[0].season<year]


def score(rows, predicted, full):
    bm=[]; cm=[]; bt=[]; ct=[]; b=c=decided=b_only=c_only=0
    for (g,_,_),pred,base in zip(rows,predicted,full,strict=True):
        fy,fm=base["total"],base["home_margin"]
        out=mbb.scores(pred); cy,cmargin=out["total"],out["home_margin"]
        target=g.scores[0]-g.scores[1]; total=sum(g.scores)
        bm.append(abs(fm-target)); cm.append(abs(cmargin-target))
        bt.append(abs(fy-total)); ct.append(abs(cy-total))
        if fm and cmargin and target:
            decided+=1
            fb=(fm>0)==(target>0); cb=(cmargin>0)==(target>0)
            b+=fb; c+=cb; b_only+=fb and not cb; c_only+=cb and not fb
    return {"prediction_pairs":len(rows),"winner_pairs":decided,"full_winners":b,"policy_winners":c,
            "full_only":b_only,"policy_only":c_only,"full_margin_mae":mean(bm),"policy_margin_mae":mean(cm),
            "full_total_mae":mean(bt),"policy_total_mae":mean(ct)}


def compare(rows,years,policies):
    output={}
    for year in years:
        slate=[r for r in rows if r[0].season==year]
        if not slate:
            raise ValueError(f"No evaluable finals for ending season {year}")
        result={}
        full=None
        for policy in policies:
            training=training_rows(rows,year,policy)
            predictions=mbb.predict(mbb.fit(training),slate)
            if full is None:
                full=[mbb.scores(x) for x in predictions]
            result[policy]={"training_games":len(training),"first_training_season":min(r[0].season for r in training),
                            "last_training_season":max(r[0].season for r in training),**score(slate,predictions,full)}
            print(year,policy,json.dumps(result[policy],sort_keys=True),flush=True)
        output[year]=result
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--years",type=int,nargs="+",default=HOLDOUTS)
    p.add_argument("--policies",nargs="+",choices=WINDOWS,default=WINDOWS)
    p.add_argument("--cache",type=Path,default=Path("/tmp/ncaam-training-window-inputs"))
    p.add_argument("--output",type=Path,default=Path("/tmp/ncaam-training-window-results.json"))
    p.add_argument("--as-of",default="2026-12-12T19:02:00+00:00")
    p.add_argument("--offline",action="store_true")
    a=p.parse_args()
    now=datetime.fromisoformat(a.as_of)
    if now.tzinfo is None:
        p.error("--as-of must include a timezone")
    if not a.policies or a.policies[0]!="full_1985":
        p.error("first policy must be full_1985")
    a.cache.mkdir(parents=True,exist_ok=True)
    src=Inputs(a.cache,a.offline)
    games,advanced=load_mbb(src,min(2026,max(a.years)))
    if 2027 in a.years:
        live=src.fetch("schedule_2027",mbb.SCHEDULE_URL.format(season=2027))
        boxes=src.fetch("box_2027",mbb.TEAM_BOX_URL.format(season=2027))
        games.extend(mbb.current_schedule(live,2027))
        advanced.update(mbb.current_box_advanced(boxes))
    rows=[row for row in mbb.feature_rows(games,now,advanced) if row[0].scores is not None and row[0].date+mbb.GUARD<=now]
    out={"data_cutoff":now.isoformat(),"input_sha256":src.digests,
         "design":"Production Ridge/boost blend and age weights, pregame features held fixed, prior seasons only in fitting. No betting attribution.",
         "results":compare(rows,a.years,a.policies)}
    a.output.write_text(json.dumps(out,indent=2,sort_keys=True)+"\n")


if __name__=="__main__":
    main()
