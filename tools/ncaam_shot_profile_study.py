"""Replay three-point matchup features against the production NCAAM ML."""
import argparse
from collections import defaultdict, deque
import csv
from datetime import datetime, timezone
import io
import json
from math import isfinite
from pathlib import Path
from statistics import mean

from college_basketball import project as mbb
from tools.ncaa_opponent_study import Inputs, load_mbb

HOLDOUT = (2024, 2025, 2026)
WIDTH = 16


def load_shots(*archive):
    rows={}
    bad=set()
    for raw in archive:
        for r in csv.DictReader(io.StringIO(raw)):
            try:
                ids=(str(r["WTeamID"]),str(r["LTeamID"]))
                key="-".join((str(r["Season"]),str(r["DayNum"]),*ids))
                pairs=tuple(tuple(int(r[side+k]) for k in ("FGA","FGA3","FGM3"))
                            for side in ("W","L"))
            except (KeyError,ValueError,TypeError):
                continue
            if ids[0]==ids[1] or any(not 0<=made<=three<=all_<=160 or not all_
                                     for all_,three,made in pairs):
                continue
            v=dict(zip(ids,pairs))
            if key in rows and rows[key]!=v:
                bad.add(key)
            rows[key]=v
    return {k:v for k,v in rows.items() if k not in bad}


def team_style(hist):
    weighted=[(.89**n, own, opp) for n,(own,opp) in enumerate(reversed(hist))]
    result=[]
    for side in (1,2):
        all_=sum(row[0]*row[side][0] for row in weighted)
        three=sum(row[0]*row[side][1] for row in weighted)
        made=sum(row[0]*row[side][2] for row in weighted)
        # Shrink shot mix and accuracy independently toward reasonable prior rates.
        result.extend(((three+104*.36)/(all_+104), (made+56*.34)/(three+56)))
    return result


def style_rows(games, observed, now):
    ordered=sorted(games,key=lambda g:(g.date,g.id))
    finals=[g for g in ordered if g.scores is not None and g.date+mbb.GUARD<=now]
    history=defaultdict(lambda:deque(maxlen=12))
    i=0
    for game in ordered:
        while i<len(finals) and finals[i].date+mbb.GUARD<=min(now,game.date):
            old=finals[i]
            vals=observed.get(old.id,{})
            h,a=old.home_id,old.away_id
            if h!=a and h in vals and a in vals:
                history[old.season,h].append((vals[h],vals[a]))
                history[old.season,a].append((vals[a],vals[h]))
            i+=1
        h,a=(history[game.season,k] for k in (game.home_id,game.away_id))
        if min(len(h),len(a))<4:
            yield game,None
            continue
        hp,ap=team_style(h),team_style(a)
        vector=[*hp,*ap,len(h),len(a),
                (hp[0]+ap[2])/2,(ap[0]+hp[2])/2,
                (hp[1]+ap[3])/2,(ap[1]+hp[3])/2,
                hp[0]-ap[2],ap[0]-hp[2]]
        assert len(vector)==WIDTH and all(isfinite(v) for v in vector)
        yield game,vector


def compare(games,boxes,shots,years,now):
    rows=[]
    for (game,x,p),(other,style) in zip(mbb.feature_rows(games,now,boxes),style_rows(games,shots,now),strict=True):
        if game is not other: raise ValueError("Misaligned game order")
        if game.scores is None or game.date+mbb.GUARD>now:continue
        rows.append(((game,x,p),(game,[*x,*(style or [0.]*WIDTH),int(style is not None)],p),style is not None))
    output={}
    for year in years:
        training=[r for r in rows if r[0][0].season<year]
        slate=[r for r in rows if r[0][0].season==year]
        eligible=[r for r in slate if r[2]]
        tr0,tr1,_=map(list,zip(*training))
        te0,te1,_=map(list,zip(*eligible))
        base=mbb.predict(mbb.fit(tr0),te0)
        new=mbb.predict(mbb.fit(tr1),te1)
        games_n=hits_a=hits_b=0
        error=[[],[],[],[]]
        for (g,_,_),(b,c) in zip(te0,zip(base,new,strict=True),strict=True):
            bp,cp=mbb.scores(b),mbb.scores(c)
            target=g.scores[0]-g.scores[1]
            total=sum(g.scores)
            bm,cm=bp["home_margin"],cp["home_margin"]
            if target and bm and cm:
                games_n+=1
                hits_a+=(bm>0)==(target>0)
                hits_b+=(cm>0)==(target>0)
            for bucket, e in zip(error,(abs(bm-target),abs(cm-target),abs(bp["total"]-total),abs(cp["total"]-total))):
                bucket.append(e)
        output[str(year)]={"training":len(training),"season_games":len(slate),"eligible":len(eligible),
                           "decided_pairs":games_n,"baseline_winners":hits_a,"shot_winners":hits_b,
                           "baseline_margin_mae":round(mean(error[0]),3),"shot_margin_mae":round(mean(error[1]),3),
                           "baseline_total_mae":round(mean(error[2]),3),"shot_total_mae":round(mean(error[3]),3)}
        print(year,output[str(year)],flush=True)
    return output


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache",type=Path,default=Path("/tmp/bb-style-data"))
    parser.add_argument("--offline",action="store_true")
    parser.add_argument("--output",type=Path,default=Path("/tmp/bb-style-study.json"))
    args=parser.parse_args()
    args.cache.mkdir(parents=True,exist_ok=True)
    inputs=Inputs(args.cache,args.offline)
    games,boxes=load_mbb(inputs,max(HOLDOUT))
    shots=load_shots(inputs.fetch("detailed",mbb.DETAILED_URL),inputs.fetch("tourney_detailed",mbb.TOURNEY_DETAILED_URL))
    data={"scope":"NCAAM ML, source matches only, no DraftKings spread or total grading",
          "holdouts":compare(games,boxes,shots,HOLDOUT,datetime.now(timezone.utc)),
          "input_sha256":inputs.digests}
    args.output.write_text(json.dumps(data,indent=2,sort_keys=True)+"\n")


if __name__=="__main__":
    main()
