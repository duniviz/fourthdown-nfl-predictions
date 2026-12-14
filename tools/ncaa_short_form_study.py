"""Test opponent-aware recent form without changing any live model."""
import argparse
from collections import defaultdict,deque
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
from statistics import mean

from college import project as fbs
from college_basketball import project as mbb
from tools.ncaa_opponent_study import Inputs, combine, load_mbb, opponent_rows
from tools.ncaam_external_ratings import read_bundle, snapshot_for, rating_projection

YEARS={"football":(2023,2024,2025),"basketball":(2024,2025,2026)}


def football(source, years):
    games=[]
    for y in range(fbs.FIRST_SEASON,max(years)+1):
        games.extend(fbs.load_games(source.fetch(f"fbs-schedule-{y}",fbs.SCHEDULE.format(season=y)),y))
    return games,fbs.features(games,datetime.now(timezone.utc))


def hoops(source,path,years,now):
    games,metrics=load_mbb(source,max(years))
    ratings={}
    digest={}
    for year in years:
        raw=(path/f"{year}.zip").read_bytes()
        digest[str(year)]=hashlib.sha256(raw).hexdigest()
        ratings[year]=read_bundle(raw)
    def original():
        for (g,x,reg),(g2,_,op,weight) in zip(mbb.feature_rows(games,now,metrics),
                opponent_rows(games,now,"basketball",metrics),strict=True):
            if g is not g2:raise ValueError("Mismatched game")
            data=snapshot_for(g,ratings.get(g.season,{}))
            p=combine(combine(reg,op,weight),rating_projection(*data,g.neutral),.35) if data else reg
            yield g,x,p
    return original(),digest


def replay(raw,sport,years,now):
    name=lambda g:(g.home_id,g.away_id) if sport=="football" else (mbb.canon(g.home),mbb.canon(g.away))
    t=lambda g:g.time if sport=="football" else g.date
    guard=fbs.FINAL_GUARD if sport=="football" else mbb.GUARD
    formatter=fbs.prediction if sport=="football" else mbb.scores
    rows=list(raw)
    finals=[(g,p) for g,_,p in rows if g.scores and t(g)+guard<=now]
    history=defaultdict(lambda:deque(maxlen=3))
    j=0
    found={str(y):{"counts":[0,0,0],"errors":[[],[]]} for y in years}
    for g,_,base in rows:
        while j<len(finals) and t(finals[j][0])+guard<=min(t(g),now):
            prev,p=finals[j]
            margin=prev.scores[0]-prev.scores[1]-p[0]
            cap=max(-25,min(25,margin))
            h,a=name(prev)
            if h and a and h!=a:
                history[prev.season,h].append(cap)
                history[prev.season,a].append(-cap)
            j+=1
        if g.season not in years or not g.scores: continue
        h,a=name(g)
        h3,a3=(history[g.season,k] for k in (h,a))
        if min(len(h3),len(a3))<3:continue
        # Reduce small-sample noise: two zero-residual pseudo games per side.
        delta=.25*(sum(h3)/(len(h3)+2)-sum(a3)/(len(a3)+2))
        cur=formatter(base)["home_margin"]
        new=formatter((base[0]+delta,base[1]))["home_margin"]
        outcome=g.scores[0]-g.scores[1]
        box=found[str(g.season)]
        if cur and new and outcome:
            box["counts"][0]+=1
            box["counts"][1]+=(cur>0)==(outcome>0)
            box["counts"][2]+=(new>0)==(outcome>0)
        for err,m in zip(box["errors"],(cur,new)):
            err.append(abs(m-outcome))
    return {year:dict(zip(("paired_winners","current_hits","short_form_hits"),entry["counts"]),
                      current_margin_mae=round(mean(entry["errors"][0]),3),
                      short_form_margin_mae=round(mean(entry["errors"][1]),3))
            for year,entry in found.items()}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sport",choices=YEARS,required=True)
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--trank",type=Path)
    p.add_argument("--offline",action="store_true")
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    now=datetime.now(timezone.utc)
    args.cache.mkdir(parents=True,exist_ok=True)
    source=Inputs(args.cache,args.offline)
    years=YEARS[args.sport]
    if args.sport=="football":
        _,features=football(source,years); extra={}
    else:
        if not args.trank:p.error("--trank is required for basketball")
        features,extra=hoops(source,args.trank,years,now)
    report={"sport":args.sport,"market":"winner; no verified DraftKings line replay",
            "results":replay(features,args.sport,years,now),
            "source_sha256":source.digests,"trank_sha256":extra}
    args.output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(report["results"])

if __name__=="__main__": main()
