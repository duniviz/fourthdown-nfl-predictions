"""Offline weight comparison for FourthDown's Regular pre-adjustment EPA core."""
import argparse
import csv
import hashlib
import itertools
import json
from collections import defaultdict
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import numpy as np

from backtest.v2 import build_v2_predictions
from lock_receipts import verified

EAST=ZoneInfo("America/New_York")
CONTROLS=(4.,4.,.5)
MIXES=tuple(itertools.product((.6,.8,1.,1.2,1.4),repeat=2))
VARIANTS=((4.,4.,.5),(2.,4.,.5),(3.,4.,.5),(6.,4.,.5),(8.,4.,.5),
          (4.,2.,.5),(4.,6.,.5),(4.,4.,.25),(4.,4.,.75))
CENTER=44.
HOME=1.5
EPA=45.


def raw_team_epa(pbp,year,games):
    a=pl.scan_parquet(pbp/f"{year}.parquet").select("game_id","posteam","defteam","play_type","epa")
    keys=["game_id","home_team","away_team"]
    canonical=(pl.col("posteam"),pl.col("defteam"))
    if year<2020:
        aliases={**({"LAC":"SD"} if year==2016 else {}),"LV":"OAK"}
        a=a.with_columns(*(x.replace(aliases).alias(k) for x,k in zip(canonical,("posteam","defteam"))))
    checked=(a.filter(pl.col("play_type").is_in(["run","pass"]) & pl.col("epa").is_finite())
             .join(pl.DataFrame(games).select(keys).lazy(),on="game_id",how="inner")
             .filter(((pl.col("posteam")==pl.col("home_team")) & (pl.col("defteam")==pl.col("away_team"))) |
                     ((pl.col("posteam")==pl.col("away_team")) & (pl.col("defteam")==pl.col("home_team")))))
    off=checked.group_by("game_id","posteam").agg(pl.col("epa").mean().alias("off"),pl.len().alias("n")).rename({"posteam":"team"})
    de=checked.group_by("game_id","defteam").agg(pl.col("epa").mean().alias("de")).rename({"defteam":"team"})
    joined=off.join(de,on=["game_id","team"]).filter(pl.col("n")>=25).collect().to_dicts()
    return {(x["game_id"],x["team"]):(x["off"],x["de"]) for x in joined}


def components(weeks,epa,params):
    half_life,prior,opponent=params
    state=defaultdict(list)
    for key,fixtures in sorted(weeks.items()):
        season,week=key
        def pre(team):
            hist=state[season,team]
            ws=[2**(-(week-w-1)/half_life) for w,_,_ in hist]
            d=prior+sum(ws)
            return (sum(u*o for u,(_,o,_) in zip(ws,hist))/d,
                    sum(u*a for u,(_,_,a) in zip(ws,hist))/d,len(hist))
        # No target result is consumed until this whole week is scored.
        starts={g[t]:pre(g[t]) for g in fixtures for t in ("home_team","away_team")}
        for g in fixtures:
            gid,h,a=(g[k] for k in ("game_id","home_team","away_team"))
            ho,hd,hn=starts[h];ao,ad,an=starts[a]
            if min(hn,an)>=3:
                yield g,(ho-ao,ad-hd),(ho+ao,ad+hd)
        for g in fixtures:
            gid,h,a=(g[k] for k in ("game_id","home_team","away_team"))
            hh,aa=epa.get((gid,h)),epa.get((gid,a))
            if hh is None or aa is None:
                continue
            ho,hd,_=starts[h];ao,ad,_=starts[a]
            state[season,h].append((week,hh[0]-opponent*ad,hh[1]-opponent*ao))
            state[season,a].append((week,aa[0]-opponent*hd,aa[1]-opponent*ho))


def pred(parts,mix,index):
    raw=(HOME if index==0 else CENTER)+EPA*sum(v*w for v,w in zip(parts,mix))
    return raw if index==0 else max(1.,raw)


def score(self, index, locks):
    n=hits=ties=0
    err=0.
    market=[0,0,0]
    for g,p in self:
        n+=1
        actual=g["actual"][index]
        err+=abs(actual-p)
        if index==0:hits+=int(p*actual>0);ties+=actual==0
        l=locks.get(g["game_id"])
        if l and (g["kickoff"],g["home_team"],g["away_team"])==l[:3] and index in l[3]:
            d=l[3][index]
            market[0]+=1;market[1]+=(p+d)*(actual+d)>0;market[2]+=actual+d==0
    result={"n":n,"mae":round(err/n,6),"official_DraftKings_n_hit_push":market}
    if index==0:result.update(winner_hits=hits,tied_finals=ties)
    return result


def uncertainty(base, challenger, index, locks):
    buckets=defaultdict(list); dk=defaultdict(list)
    def directional(p,y):return int(p*y>0)
    for (g,b),(other,c) in zip(base,challenger,strict=True):
        assert g["game_id"]==other["game_id"]
        x=g["actual"][index]; wk=g["season"],g["week"]
        buckets[wk].append((abs(c-x)-abs(b-x),directional(c,x)-directional(b,x)))
        q=locks.get(g["game_id"])
        if q and (g["kickoff"],g["home_team"],g["away_team"])==q[:3] and index in q[3]:
            s=q[3][index]
            dk[wk].append((directional(c+s,x+s)-directional(b+s,x+s),))
    def interval(bins):
        if not bins:return []
        lengths=np.array([len(v) for v in bins.values()])
        totals=np.array([np.array(v).sum(0) for v in bins.values()])
        draw=np.random.default_rng(237).integers(0,len(lengths),size=(6000,len(lengths)))
        rates=totals[draw].sum(1)/lengths[draw].sum(1)[:,None]
        return np.percentile(rates,[2.5,97.5],axis=0).T.round(6).tolist()
    intervals=interval(buckets)
    return {"MAE_delta_95_pct":intervals[0],
            "winner_hit_rate_delta_95_pct":intervals[1] if index==0 else None,
            "DK_hit_rate_delta_95_pct":next(iter(interval(dk)),None),
            "weekly_blocks":len(buckets),"DK_weekly_blocks":len(dk)}

def frozen_delta(base, challenger, index, locks, raw_locks):
    # Apply only the offline EPA-core difference to the official saved
    # Regular forecast; its QB/injury overlay is not reconstructed or removed.
    frozen=[]
    amended=[]
    field=("projected_margin_home","projected_total")[index]
    for (g,b),(other,c) in zip(base,challenger,strict=True):
        assert g["game_id"]==other["game_id"]
        locked=locks.get(g["game_id"])
        if (not locked or (g["kickoff"],g["home_team"],g["away_team"])!=locked[:3]
                or index not in locked[3]):
            continue
        value=raw_locks[g["game_id"]].get(field)
        if not isinstance(value,(int,float)):continue
        frozen.append((g,value))
        amended.append((g,value+c-b))
    return {"label":"counterfactual replay, not a previously published forecast",
            "current":score(frozen,index,locks),"challenger":score(amended,index,locks)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("games","pbp","locks","output"):p.add_argument("--"+k,type=Path,required=True)
    args=p.parse_args()
    epa={}
    weeks=defaultdict(list)
    allgames=[]
    for r in csv.DictReader(args.games.open()):
        y,w=int(r["season"]),int(r["week"])
        if r["game_type"]!="REG" or not 2016<=y<=2026 or not(r["gametime"] and r["home_score"] and r["away_score"]) or r["gameday"]>"2026-12-12":
            continue
        k=datetime.fromisoformat(r["gameday"]+"T"+r["gametime"]).replace(tzinfo=EAST)
        if k+timedelta(hours=8)>datetime.fromisoformat("2026-12-12T19:11:00+00:00"):
            continue
        h,a=int(r["home_score"]),int(r["away_score"])
        allgames.append(dict(r,season=y,week=w,kickoff=k,actual=(h-a,h+a)))
    bad=set()
    for y in range(2016,2027):
        gs=[g for g in allgames if g["season"]==y]
        epa.update(raw_team_epa(args.pbp,y,gs))
        for w in {g["week"] for g in gs}:
            first=min(g["kickoff"] for g in gs if g["week"]==w)
            if any(g["week"]<w and g["kickoff"]+timedelta(hours=8)>first for g in gs):bad.add((y,w))
    for g in allgames:
        weeks[g["season"],g["week"]].append(g)
    data={sp:list(components(weeks,epa,sp)) for sp in VARIANTS}
    team=[dict(season=g["season"],week=g["week"],team=t,offense_epa=epa[g["game_id"],t][0],
               defense_epa=epa[g["game_id"],t][1]) for g in allgames for t in (g["home_team"],g["away_team"])
          if (g["game_id"],t) in epa]
    reference={x["game_id"]:x for x in build_v2_predictions(allgames,team)}
    for g,margin,total in data[CONTROLS]:
        r=reference[g["game_id"]]
        assert abs(pred(margin,(1.,1.),0)-r["pred_margin"])<.000051
        assert abs(pred(total,(1.,1.),1)-r["pred_total"])<.000051
    locks=verified(args.locks)
    raw_locks={r["game_id"]:r for r in json.loads(args.locks.read_text())["records"]}
    results={}
    default=(CONTROLS,(1.,1.))
    for i,m in enumerate(("margin","total")):
        def rows(v,years):
            params,mix=v
            return [(g,pred((a,b)[i],mix,i)) for g,a,b in data[params]
                    if g["season"] in years and (g["season"],g["week"]) not in bad]
        dev={v:score(rows(v,range(2019,2023)),i,{}) for v in itertools.product(VARIANTS,MIXES)}
        rank=lambda v:(-dev[v]["winner_hits"] if i==0 else 0,dev[v]["mae"],v!=default,v)
        winner=min(dev,key=rank)
        years=range(2023,2027)
        results[m]={"selected":winner,"development_current":dev[default],"development_selected":dev[winner],
                     "holdout":{"current":score(rows(default,years),i,locks),"challenger":score(rows(winner,years),i,locks)},
                     "paired_week_bootstrap":uncertainty(rows(default,years),rows(winner,years),i,locks),
                     "official_regular_overlay":frozen_delta(rows(default,years),rows(winner,years),i,locks,raw_locks),
                     "holdout_by_season":{y:{"current":score(rows(default,{y}),i,locks),
                                             "challenger":score(rows(winner,{y}),i,locks)} for y in years}}
    out={"production_changed":False,"v2_parity_games":len(reference),"configurations_per_market":len(VARIANTS)*len(MIXES),
         "development_seasons":[2019,2020,2021,2022],"untouched_holdout_seasons":[2023,2024,2025,2026],
         "notes":"Base EPA only. Does not reconstruct live QB/injury adjustments or selected game-card ML. Offense and defense scaling change the points per EPA independently. Seasons are evaluated in order with identical earlier-week inputs.",
         "results":results}
    args.output.write_text(json.dumps(out,indent=2)+"\n")
    print(json.dumps(out,indent=2))


if __name__=="__main__":
    main()
