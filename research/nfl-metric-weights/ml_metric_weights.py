"""Tune importance of NFL metric blocks on earlier years, then replay a holdout."""
import argparse,csv,json,hashlib
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from lock_receipts import verified

GROUPS = {
    "week": (0,),
    "points_scored": (1,3),
    "points_allowed": (2,4),
    "offense_epa": (5,15),
    "success_rate": (6,16),
    "plays_per_game": (7,17),
    "pass_rate": (8,18),
    # The underlying builder's QB EPA proxy duplicates pass EPA. Tune together.
    "pass_epa_and_duplicate_qb_proxy": (9,13,19,23),
    "rush_epa": (10,20),
    "defense_epa_allowed": (11,21),
    "red_zone_play_share": (12,22),
    "completion_pct_over_expected": (14,24),
}
WEEK_GUARD=timedelta(hours=8)
ET=ZoneInfo("America/New_York")
ALPHA=100.


def designs():
    yield "equal",np.ones(25)
    for group,idx in GROUPS.items():
        for multiplier in (0,.5,2):
            w=np.ones(25); w[list(idx)]=multiplier
            yield f"{group}:{multiplier:g}",w
    for name,more,less in (
        ("epa_over_score",("offense_epa","defense_epa_allowed"),("points_scored","points_allowed")),
        ("score_over_epa",("points_scored","points_allowed"),("offense_epa","defense_epa_allowed")),
        ("pace_and_mix",("plays_per_game","pass_rate"),()),
        ("pass_over_rush",("pass_epa_and_duplicate_qb_proxy",),("rush_epa",)),
        ("rush_over_pass",("rush_epa",),("pass_epa_and_duplicate_qb_proxy",)),
        ("defense_over_offense",("defense_epa_allowed",),("offense_epa",)),
    ):
        w=np.ones(25)
        for group in more:w[list(GROUPS[group])]=2
        for group in less:w[list(GROUPS[group])]=.5
        yield name,w


def predictor(x,y,test,paths):
    mean=x.mean(0); sd=x.std(0); sd[sd==0]=1
    z=(x-mean)/sd; zt=(test-mean)/sd
    ymean=y.mean(0)
    gram=z.T@z; xy=z.T@(y-ymean)
    for name,weights in paths:
        j=np.flatnonzero(weights)
        # Equivalent to scaling the standardized columns once and fitting
        # Ridge. Scaling raw columns before standardization would do nothing.
        coeff=np.linalg.solve(gram[np.ix_(j,j)]+np.diag(ALPHA/weights[j]**2),xy[j])
        yield name,zt[:,j]@coeff+ymean


def schedule_rows(path):
    raw={}
    for r in csv.DictReader(path.open()):
        if r["game_type"]!="REG" or not(r["gametime"] and r["home_score"] and r["away_score"]):
            continue
        k=datetime.fromisoformat(r["gameday"]+"T"+r["gametime"]).replace(tzinfo=ET)
        raw[r["game_id"]]=(k,r["home_team"],r["away_team"],
                            (int(r["home_score"])-int(r["away_score"]),int(r["home_score"])+int(r["away_score"])),
                            (int(r["season"]),int(r["week"])))
    return raw


def collect(paths,inputs,games,locks,cutoff):
    rows=[]
    for f in inputs:
        r=games.get(f["game_id"])
        if not r or r[0]+WEEK_GUARD>cutoff:continue
        ts,h,a,target,key=r
        if target!=(f["margin"],f["total"]) or key!=(f["season"],f["week"]):
            raise ValueError(f"Feature identity disagreement: {f['game_id']}")
        candidate=locks.get(f["game_id"])
        line=candidate[3] if candidate and (ts,h,a)==candidate[:3] else {}
        rows.append((key,ts,f["extended"],target,line,f["game_id"]))
    if len({r[5] for r in rows})!=len(rows):
        raise ValueError("Duplicate game rows")
    out={}
    for wk in sorted({r[0] for r in rows if 2019<=r[0][0]<=2026}):
        slate=[r for r in rows if r[0]==wk]
        first=min(r[1] for r in slate)
        # Skip a target week if an earlier-numbered game could still be
        # unsettled; the archived feature rows use previous numbered weeks.
        if any(key[0]==wk[0] and key<wk and k+WEEK_GUARD>first
               for k,h,a,s,key in games.values()):
            continue
        train=[r for r in rows if r[0]<wk and r[1]+WEEK_GUARD<=first]
        if len(train)<200:
            continue
        preds=dict(predictor(np.asarray([r[2] for r in train]),np.asarray([r[3] for r in train]),
                             np.asarray([r[2] for r in slate]),paths))
        out[wk]=(slate,preds)
    return out


def score(windows,name,index,detailed=False):
    n,hits,ties,err=0,0,0,0.
    markets=[0,0,0]
    for slate,preds in windows:
        for r,p in zip(slate,preds[name][:,index],strict=True):
            y=r[3][index]
            n+=1;err+=abs(float(p-y))
            if index==0:hits+=int(p*y>0);ties+=y==0
            if index in r[4]:
                s=r[4][index]
                markets[0]+=1
                markets[1]+=int((p+s)*(y+s)>0)
                markets[2]+=(y+s)==0
    res={"n":n,"mae":round(err/n,6)}
    if index==0:res.update(winner_hits=hits,tied_finals=ties)
    if detailed:res["official_DraftKings_n_hit_push"]=markets
    return res


def summarize(data,paths):
    tune=[r for wk,r in data.items() if wk[0]<=2022]
    hold=[r for wk,r in data.items() if wk[0]>=2023]
    records={}
    for i,m in enumerate(("margin","total")):
        screened={g:score(tune,g,i) for g,_ in paths}
        if i==0:
            rank=lambda k:(-screened[k]["winner_hits"],screened[k]["mae"],k!="equal",k)
        else:
            rank=lambda k:(screened[k]["mae"],k!="equal",k)
        selected=min(screened,key=rank)
        records[m]={"selected_on_2019_2022_only":selected,"development":screened,
                    "holdout":{"equal":score(hold,"equal",i,True),selected:score(hold,selected,i,True)},
                    "holdout_by_season":{str(y):{g:score([r for wk,r in data.items() if wk[0]==y],g,i,True)
                                                for g in {"equal",selected}} for y in range(2023,2027)}}
    return records


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("features","games","locks","output"):
        p.add_argument("--"+k,type=Path,required=True)
    args=p.parse_args()
    paths=list(designs())
    cut=datetime.fromisoformat("2026-12-12T19:11:00+00:00")
    matched=collect(paths,json.loads(args.features.read_text())["data"],schedule_rows(args.games),verified(args.locks),cut)
    results=summarize(matched,paths)
    args.output.write_text(json.dumps({"production_changed":False,
        "design":"Same Ridge alpha and chronological paired inputs. Alter a standardized team's paired feature shrinkage, then relearn coefficients. 2019–22 development only; selected models and equal-weight comparator shown on untouched 2023–26 results.",
        "candidate_count":len(paths),"groups":GROUPS,"results":results,
        "sha256":{k:hashlib.sha256(getattr(args,k).read_bytes()).hexdigest() for k in ("features","games","locks")}},indent=2)+"\n")
    for k,r in results.items():print(k,r["selected_on_2019_2022_only"],r["holdout"],r["holdout_by_season"],flush=True)


if __name__=="__main__":
    main()
