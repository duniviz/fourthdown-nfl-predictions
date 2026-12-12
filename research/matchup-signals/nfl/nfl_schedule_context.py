"""Research-only forecast trial: body-clock travel and short road turnarounds."""
import argparse,csv,json,math
from collections import defaultdict
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ZONES = {}
for zone, clubs in {
    "America/New_York":"ATL BAL BUF CAR CIN CLE DET IND JAC JAX MIA NE NYG NYJ PHI PIT TB WAS WSH",
    "America/Chicago":"CHI DAL GB HOU KC MIN NO TEN",
    "America/Denver":"DEN",
    "America/Phoenix":"ARI",
    "America/Los_Angeles":"LA LAR LAC LV OAK SD SEA SF",
}.items():
    for c in clubs.split():
        ZONES[c]=ZoneInfo(zone)
FINAL_LAG=timedelta(hours=8)
ET=ZoneInfo("America/New_York")
POLICIES=("production_ridge","rest_control","body_clock","road_turnaround","both")


def stamp(s):
    return datetime.fromisoformat(s.replace("Z","+00:00"))


def context(game, kickoff, prior_home, prior_away):
    h,a=game["home_team"],game["away_team"]
    rest_h,rest_a=(int(game[k+"_rest"]) for k in ("home","away"))
    rest=[min(rest_h,14),min(rest_a,14),int(rest_h<7),int(rest_a<7),float(game["div_game"]=="1")]
    zh,za=ZONES[h],ZONES[a]
    ht,at=kickoff.astimezone(zh),kickoff.astimezone(za)
    th,ta=ht.hour+ht.minute/60,at.hour+at.minute/60
    z=(ht.utcoffset()-at.utcoffset()).total_seconds()/3600
    # Body clock is defined by home time zone, not assumed travel itinerary.
    clock=[z,abs(z),max(0,12-ta),max(0,ta-20),
           (abs(17-th)-abs(17-ta)),z*int(rest_a<7)]
    # Strictly prior games, from the travel schedule, not private trip records.
    away_streak=int(prior_away[-1][3]) if prior_away else 0
    home_streak=int(prior_home[-1][3]) if prior_home else 0
    road=[away_streak,home_streak,away_streak*int(rest_a<7),abs(z)*away_streak]
    return rest,clock,road


def load(path, asof):
    with path.open(newline="") as f:
        raw=list(csv.DictReader(f))
    settled=[]
    for g in raw:
        if g["game_type"]!="REG" or int(g["season"])<2016 or not (g["home_score"] and g["away_score"] and g["gametime"]):
            continue
        k=datetime.fromisoformat(g["gameday"]+"T"+g["gametime"]).replace(tzinfo=ET)
        if k+FINAL_LAG>asof:
            continue
        settled.append((k,g))
    history=defaultdict(list); result=[]
    for k,g in sorted(settled,key=lambda x:x[0]):
        y,w=int(g["season"]),int(g["week"])
        h,a=g["home_team"],g["away_team"]
        hs,aw=int(g["home_score"]),int(g["away_score"])
        H,A=history[y,h],history[y,a]
        if g["location"]=="Home" and h in ZONES and a in ZONES and all(g.get(x+"_rest") for x in ("away","home")):
            prior=lambda rows:[r for r in rows if r[0]<w and r[4]+FINAL_LAG<=k][-5:]
            H5,A5=prior(H),prior(A)
            if min(len(H5),len(A5))>=3:
                basic=[sum(x[i] for x in rows)/len(rows) for rows in (H5,A5) for i in (1,2)]+[w]
                rest,clock,road=context(g,k,H5,A5)
                vectors=dict(production_ridge=basic,rest_control=basic+rest,body_clock=basic+rest+clock,
                             road_turnaround=basic+rest+road,both=basic+rest+clock+road)
                result.append((y,w,k,g["game_id"],h,a,(hs-aw,hs+aw),vectors))
        H.append((w,hs,aw,False,k))
        A.append((w,aw,hs,True,k))
    return result


def verified(path):
    result={}
    for r in json.loads(path.read_text())["records"]:
        if r.get("source")!="DraftKings" or r.get("lock_status")!="official":
            continue
        try:
            k,c,f=map(stamp,(r["kickoff_utc"],r["captured_at_utc"],r["forecast_at_utc"]))
            if not f<=c<k:
                continue
        except (KeyError,TypeError,ValueError,AttributeError):
            continue
        lines={}
        for i,field in enumerate(("home_spread","total")):
            try:
                q,o=map(stamp,(r["dk_"+field+"_updated_at_utc"],r["dk_"+field+"_observed_at_utc"]))
                line=float(r["dk_"+field])
                if q<=o<=c and math.isfinite(line):
                    lines[i]=line if i==0 else -line
            except (KeyError,TypeError,ValueError,AttributeError):
                continue
        result[r["game_id"]]=(k,r["home"],r["away"],lines)
    return result


def fit_predict(earlier, slate, name):
    train=[r[7][name] for r in earlier]
    test=[r[7][name] for r in slate]
    return make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(train,[r[6] for r in earlier]).predict(test)


def grades(paired, locks):
    out={}
    for name in POLICIES:
        rows=paired[name]; n=len(rows)
        dk=[[0,0,0],[0,0,0]]
        hit=0; ties=0; errors=[0.,0.]
        for r,p in rows:
            y,w,k,g,h,a,actual,_=r
            ties+=actual[0]==0
            hit+=int(p[0]*actual[0]>0)
            for i in range(2):
                errors[i]+=abs(p[i]-actual[i])
            saved=locks.get(g)
            if saved and (k,h,a)==saved[:3]:
                for i,line in saved[3].items():
                    dk[i][0]+=1
                    dk[i][1]+=int((p[i]+line)*(actual[i]+line)>0)
                    dk[i][2]+=actual[i]+line==0
        out[name]={"games":n,"winner_hits":hit,"winner_ties":ties,
                   "margin_mae":round(errors[0]/n,5),"total_mae":round(errors[1]/n,5),
                   "verified_dk_spread_n_hit_push":dk[0],"verified_dk_total_n_hit_push":dk[1]}
    return out


def evaluate(rows,locks):
    paired=defaultdict(list)
    by_week=defaultdict(list)
    for r in rows:
        by_week[r[:2]].append(r)
    for (y,w),slate in sorted(by_week.items()):
        if y<2022:
            continue
        cutoff=min(r[2] for r in slate)
        earlier=[r for r in rows if r[:2]<(y,w) and r[2]+FINAL_LAG<=cutoff]
        if len(earlier)<200:
            raise ValueError("Insufficient prior-week training inputs")
        for name in POLICIES:
            paired[name].extend(zip(slate,fit_predict(earlier,slate,name),strict=True))
    result={"all":grades(paired,locks),"by_year":{}}
    for y in range(2022,2027):
        result["by_year"][y]=grades({p:[x for x in items if x[0][0]==y]
                                     for p,items in paired.items()},locks)
    # Diagnostic only, not tune an effect on one team's travel pattern.
    result["body_clock_large"]=grades({p:[x for x in items if abs(x[0][7]["body_clock"][10])>=2]
                                      for p,items in paired.items()},locks)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--games",type=Path,required=True)
    p.add_argument("--locks",type=Path,default=Path("data/game-official-pregame-locks.json"))
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--asof",type=stamp,default="2026-12-12T19:08:00+00:00")
    a=p.parse_args()
    data=evaluate(load(a.games,a.asof),verified(a.locks))
    a.output.write_text(json.dumps(data,indent=2)+"\n")
