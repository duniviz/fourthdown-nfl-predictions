"""Small archived opening-market comparison. No live trading or publishing."""
import argparse,csv,hashlib,json,re
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date,datetime,timezone
from pathlib import Path
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from college import project as fbs
from college_basketball import project as mbb
from tools.ncaa_opponent_study import Inputs,combine,load_mbb,market_result,opponent_rows
from tools.ncaam_external_ratings import name_key,rating_projection,read_bundle,snapshot_for

ZONE=ZoneInfo("America/Chicago")
URL=("https://sports.core.api.espn.com/v2/sports/basketball/leagues/"
     "mens-college-basketball/events/{gid}/competitions/{gid}/odds")
SAMPLE=40
BOOKS={2025:"espnbet",2026:"draftkings"}


def jget(d,*path):
    for key in path:
        d=d.get(key) if isinstance(d,dict) else None
    return d


def norm(x):return re.sub("[^a-z0-9]","",str(x).lower())


def team_id_in(value):
    m=re.search(r"/teams/(\d+)(?:\?|$)",str(value))
    return m[1] if m else None


def quote(row,period):
    def num(*root):
        for field in ("alternateDisplayValue","american"):
            v=jget(row,*root,field)
            if isinstance(v,str) and v.strip().upper() in ("PK","PICK","PICK'EM"):return 0.
            p=fbs.number(v)
            if p is not None:return p
        return None
    home,away=(num(side,period,"pointSpread") for side in ("homeTeamOdds","awayTeamOdds"))
    total=num(period,"total")
    mlh,mla=(num(side,period,"moneyLine") for side in ("homeTeamOdds","awayTeamOdds"))
    # A decimal `value` is price, not a point spread. Require both sides to agree.
    return {"home_spread":home if home is not None and away is not None and abs(home+away)<1e-6 and abs(home)<80 else None,
            "total":total if total is not None and 75<=total<=260 else None,
            "home_ml":mlh if mlh is not None and abs(mlh)>=100 else None,
            "away_ml":mla if mla is not None and abs(mla)>=100 else None}


def source_quotes(payload,book,hid,aid):
    accepted=[]
    for row in payload.get("items",[]):
        if norm(jget(row,"provider","name"))!=book:continue
        if [team_id_in(jget(row,side,"team","$ref")) for side in ("homeTeamOdds","awayTeamOdds")]!=[hid,aid]:continue
        a,b=quote(row,"open"),quote(row,"close")
        if a["home_spread"] is not None:
            accepted.append((a,b))
    return accepted[0] if len(accepted)==1 else None


def history(cache,years):
    source=Inputs(cache/"input",True)
    games,boxes=load_mbb(source,max(years)); now=datetime.now(timezone.utc)
    archive={y:read_bundle((cache/f"{y}.zip").read_bytes()) for y in years}
    result=defaultdict(list)
    for (g,_,base),(g2,_,op,weight) in zip(mbb.feature_rows(games,now,boxes),
               opponent_rows(games,now,"basketball",boxes),strict=True):
        if g is not g2:raise ValueError("misaligned rows")
        if g.season not in years or not g.scores or g.neutral:continue
        snap=snapshot_for(g,archive[g.season])
        if not snap:continue # Pilot isolates the tested T-Rank version.
        h,a=map(name_key,(g.home,g.away))
        result[(g.date.date(),h,a)].append((g.scores,combine(combine(base,op,weight),
                           rating_projection(*snap,g.neutral),.35)))
    return result


def candidates(cache,season,index):
    output=[]
    with (cache/f"{season}.csv").open() as f:
        for r in csv.DictReader(f):
            t=mbb.dt(r.get("start_date") or r.get("date"))
            if not t or r.get("status_type_state")!="post" or str(r.get("neutral_site")).lower()!="false":continue
            day=t.astimezone(ZONE).date()
            if not date(season,2,1)<=day<=date(season,2,21):continue
            names=[r.get(side+"_location") or r.get(side+"_display_name") for side in ("home","away")]
            key=(day,*map(name_key,names))
            entries=index.get(key,[])
            if len(entries)!=1:continue
            try: final=int(r["home_score"]),int(r["away_score"])
            except (ValueError,KeyError):continue
            scores,regular=entries[0]
            if scores!=final:continue
            gid=r["id"]
            home,away=(r.get(s+"_team_id") or r.get(s+"_id") for s in ("home","away"))
            if all((gid,home,away)):output.append((gid,home,away,scores,regular))
    # Predetermined stable sample, independent of odds, teams, or test performance.
    output.sort(key=lambda x:hashlib.sha256(("espn-market-pilot-v1|"+x[0]).encode()).hexdigest())
    return output


def by_market(rows):
    results={k:Counter() for k in ("winner","spread","total")}
    for _,final,regular,opening,closing in rows:
        hm,ht=final[0]-final[1],sum(final)
        om=-opening["home_spread"]
        ot=opening["total"]
        adjusted=(.5*(om+regular[0]), None if ot is None else .5*(ot+regular[1]))
        # Moneyline favorite, with no spread substitute if the moneyline was absent.
        h,a=opening["home_ml"],opening["away_ml"]
        m=(a-h if h is not None and a is not None else None)
        if m and hm and regular[0] and adjusted[0]:
            res=results["winner"]
            res["paired"]+=1
            for key,guess in (("fourthdown",regular[0]),("market_favorite",m),("hybrid",adjusted[0])):
                res[key]+=(guess>0)==(hm>0)
        for key in ("spread","total"):
            if closing.get("home_spread" if key=="spread" else "total") is None or (key=="total" and adjusted[1] is None):
                results[key]["missing"]+=1;continue
            a=market_result(key,*regular,hm,ht,closing)
            b=market_result(key,*adjusted,hm,ht,closing)
            if a==b=="push":results[key]["pushes"]+=1
            elif a in ("hit","miss") and b in ("hit","miss"):
                results[key]["paired"]+=1
                results[key]["fourthdown"]+=a=="hit"
                results[key]["hybrid"]+=b=="hit"
            else:results[key]["no_picks"]+=1
    return {k:dict(v) for k,v in results.items()}


def run(cache,years,limit):
    idx=history(cache,years)
    report={}
    for year in years:
        all_games=candidates(cache,year,idx)
        todo=all_games[:limit]
        def evaluate(item):
            gid,hid,aid,final,regular=item
            path=cache/f"odds-{gid}.json"
            try:
                if not path.is_file():
                    with urlopen(URL.format(gid=gid),timeout=10) as r: data=r.read(1_500_001)
                    if len(data)>1_500_000:return None
                    path.write_bytes(data)
                payload=json.loads(path.read_bytes())
            except (OSError,ValueError):return None
            pair=source_quotes(payload,BOOKS[year],hid,aid)
            return (gid,final,regular,*pair) if pair else None
        with ThreadPoolExecutor(4) as pool:
            actual=[r for r in pool.map(evaluate,todo) if r]
        report[str(year)]={"provider":BOOKS[year],"eligible_model_joins":len(all_games),
                           "sampled":len(todo),"verified_provider_opens":len(actual),
                           "markets":by_market(actual)}
        print(year,report[str(year)],flush=True)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--limit",type=int,default=SAMPLE)
    a=p.parse_args()
    if not 1<=a.limit<=80:p.error("limit must be 1–80")
    result={"method":"Retrospective fixed opening-vs-closing pilot; ESPN archival labels, not exact quote timestamps",
            "production_changes":False,"results":run(a.cache,tuple(BOOKS),a.limit)}
    a.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")

if __name__=="__main__":main()
