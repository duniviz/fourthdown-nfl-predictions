"""Evaluate Regular NCAAM Torvik blend weights using strictly prior dated ratings."""
import argparse
from collections import Counter
from dataclasses import replace
from datetime import datetime,time,timedelta
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from college_basketball import project as mbb
from tools.ncaa_opponent_study import Inputs,combine,load_mbb,opponent_rows
from tools.ncaam_external_ratings import ARCHIVE,MAX_ARCHIVE_BYTES,name_key,rating_projection,read_bundle

CT=ZoneInfo("America/Chicago")
WEIGHTS=(0.,.15,.25,.35,.5,.65,.8,1.)
YEARS=(2023,2024,2025,2026,2027)


def snapshot(game,ratings):
    # Kaggle uses date-only games as dates, not midnight UTC instants.
    day=(game.date.date() if game.season<2027 else (game.date-timedelta(seconds=1)).astimezone(CT).date())
    hn,an=name_key(game.home),name_key(game.away)
    if not hn or not an or hn==an:return None
    for lag in range(1,mbb.MAX_TRANK_LAG_DAYS+1):
        stamp=(day-timedelta(days=lag)).strftime("%Y%m%d")
        h,a=ratings.get((stamp,hn)),ratings.get((stamp,an))
        if h and a:
            return stamp,rating_projection(h,a,game.neutral),day
    return None


def comparisons(games,advanced,archives,now):
    combos={}
    coverage={}
    base=mbb.feature_rows(games,now,advanced)
    opp=opponent_rows(games,now,"basketball",advanced)
    for (g,x,reg),(other,_,opred,oweight) in zip(base,opp,strict=True):
        assert g is other
        if g.season not in archives or g.scores is None or g.date+mbb.GUARD>now: continue
        counts=coverage.setdefault(g.season,Counter())
        counts["all_finals"]+=1
        match=snapshot(g,archives[g.season])
        if match:
            stamp,trank,day=match
            adj=combine(reg,opred,oweight)
            cut=g.date-timedelta(seconds=1)
            forecast_game=g
            if g.season<2027:
                # Only for production rating lookup: historical synthetic UTC midnight is a date label.
                forecast_game=replace(g,date=datetime.combine(day,time(19),tzinfo=CT))
                cut=forecast_game.date-timedelta(minutes=5)
            prod,_=mbb.regular_forecast(forecast_game,reg,(opred,oweight),archives[g.season],[stamp],cut)
            if prod!=combine(adj,trank,.35):raise ValueError(f"35% diverged from production rating branch for {g.id}")
            counts["with_prior_ratings"]+=1
            counts["lag_"+str((day-datetime.strptime(stamp,"%Y%m%d").date()).days)]+=1
        else:
            counts["fallback"]+=1
            adj,trank=reg,None
        combos.setdefault(g.season,[]).append((g,adj,trank))
    return combos,coverage


def eval_weight(rows,weight,control=.35):
    c=Counter(); margins=[]; totals=[]
    for g,adj,trank in rows:
        raw=combine(adj,trank,weight) if trank else adj
        live=combine(adj,trank,control) if trank else adj
        p,b=mbb.scores(raw),mbb.scores(live)
        m=g.scores[0]-g.scores[1];t=sum(g.scores)
        margins.append(abs(m-p["home_margin"]))
        totals.append(abs(t-p["total"]))
        if m and p["home_margin"] and b["home_margin"]:
            c["winner_pairs"]+=1
            bh=(m>0)==(b["home_margin"]>0)
            ph=(m>0)==(p["home_margin"]>0)
            c["full_winners"]+=bh; c["policy_winners"]+=ph
            c["incumbent_only"]+=bh and not ph; c["challenger_only"]+=ph and not bh
    return {"game_pairs":len(rows),**c,"margin_mae":mean(margins),"total_mae":mean(totals)}


def choose_weights(rows):
    # Choose once on 2023–25, before looking at separate 2026 and 2027 holdouts.
    rated=[]
    for w in WEIGHTS:
        v=eval_weight(rows,w)
        rated.append((w,v))
    def win_key(k):
        w,v=k
        delta=(v["policy_winners"]-v["full_winners"])/v["winner_pairs"]
        return -delta,v["margin_mae"],abs(.35-w)
    def total_key(k):
        w,v=k
        return v["total_mae"],abs(.35-w)
    return {"winner":min(rated,key=win_key)[0],"total_error":min(rated,key=total_key)[0]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--torvik-cache",type=Path,required=True)
    p.add_argument("--history-cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--offline",action="store_true")
    p.add_argument("--as-of",default="2026-12-12T19:18:00+00:00")
    a=p.parse_args(); now=datetime.fromisoformat(a.as_of)
    i=Inputs(a.history_cache,a.offline)
    games,advanced=load_mbb(i,2026)
    games.extend(mbb.current_schedule(i.fetch("schedule_2027",mbb.SCHEDULE_URL.format(season=2027)),2027))
    advanced.update(mbb.current_box_advanced(i.fetch("box_2027",mbb.TEAM_BOX_URL.format(season=2027))))
    archives={};hashes={}
    a.torvik_cache.mkdir(parents=True,exist_ok=True)
    for year in YEARS:
        f=a.torvik_cache/f"{year}.zip"
        if not f.is_file() and not a.offline:
            with urlopen(ARCHIVE.format(year=year),timeout=30) as r: content=r.read(MAX_ARCHIVE_BYTES+1)
            if len(content)>MAX_ARCHIVE_BYTES:raise ValueError(f"Archive too large {year}")
            read_bundle(content)
            f.write_bytes(content)
        content=f.read_bytes()
        archives[year]=read_bundle(content)
        hashes[year]=sha256(content).hexdigest()
    combos,coverage=comparisons(games,advanced,archives,now)
    policies={}
    for y,rows in combos.items():
        with_ratings=[x for x in rows if x[-1] is not None]
        if len(with_ratings)<500:raise ValueError("Insufficient dated rating coverage")
        policies[y]={"all_games":{w:eval_weight(rows,w) for w in WEIGHTS},
                     "rating_matched_only":{w:eval_weight(with_ratings,w) for w in WEIGHTS}}
        print(y,coverage[y],policies[y]["rating_matched_only"],flush=True)
    tune=[x for y in (2023,2024,2025) for x in combos[y]]
    selected=choose_weights(tune)
    a.output.write_text(json.dumps({"as_of":now.isoformat(),"source":ARCHIVE,"torvik_sha256":hashes,"base_sha256":i.digests,
         "coverage":coverage,"selection_2023_to_2025":selected,"folds":policies,
         "conventions":"Regular forecast logic otherwise unchanged. No estimates for unavailable exact DraftKings lines. Bundle replay does not reconstruct changes in live download availability; source-missing matchups retain production fallback.",
         "zero_weight":"Retains opponent-adjusted side when eligible, unchanged raw baseline when dated match absent."},indent=2,sort_keys=True)+"\n")
    print("PRIOR SELECTION",selected,flush=True)


if __name__=="__main__":
    main()
