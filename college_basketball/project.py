"""Men's college basketball score forecasts using historical game results."""
import argparse, csv, io, json, math, os, re, unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

RESULTS_URL = "https://media.githubusercontent.com/media/Nate-Cheney/March-Machine-Learning-Mania-2026/master/raw_data/MRegularSeasonCompactResults.csv"
TOURNEY_URL = "https://media.githubusercontent.com/media/Nate-Cheney/March-Machine-Learning-Mania-2026/master/raw_data/MNCAATourneyCompactResults.csv"
TEAMS_URL = "https://media.githubusercontent.com/media/Nate-Cheney/March-Machine-Learning-Mania-2026/master/raw_data/MTeams.csv"
SEASONS_URL = "https://media.githubusercontent.com/media/Nate-Cheney/March-Machine-Learning-Mania-2026/master/raw_data/MSeasons.csv"
SCHEDULE_URL = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_mens_college_basketball_schedules/mbb_schedule_{season}.csv"
ODDS_URL = "https://parlay-api.com/v1/sports/basketball_ncaab/odds"
OUT = Path("data/college-basketball.json")
FIRST_SEASON = 1985
HALF_LIFE = 7
MODEL_VERSION = "ncaam-v1-1985-forward"
GUARD = timedelta(hours=8)
LOCK_START = timedelta(minutes=55)
LOCK_END = timedelta(minutes=10)

def get(url, headers=None):
    with urlopen(Request(url, headers=headers or {"User-Agent":"FourthDown/1.0"}), timeout=90) as r:
        return r.read().decode("utf-8-sig")

def dt(value):
    try:
        x=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return x.replace(tzinfo=timezone.utc) if x.tzinfo is None else x.astimezone(timezone.utc)
    except (TypeError,ValueError): return None

def canon(value):
    s=unicodedata.normalize("NFKD",str(value or "")).encode("ascii","ignore").decode().lower()
    s=re.sub(r"[^a-z0-9]","",s)
    aliases={"uconn":"connecticut","miami":"miamiflorida","miamifl":"miamiflorida","miamioh":"miamiohio","miamifl":"miamiflorida","olemiss":"mississippi","stjohns":"stjohns"}
    return aliases.get(s,s)

@dataclass(frozen=True)
class Game:
    id:str; season:int; date:datetime; home:str; away:str; neutral:bool; scores:tuple|None

def historical(regular, tournament, teams, seasons):
    names={r["TeamID"]:r["TeamName"] for r in csv.DictReader(io.StringIO(teams))}
    zero={int(r["Season"]):dt(r["DayZero"]+"T00:00:00Z") for r in csv.DictReader(io.StringIO(seasons))}
    games={}
    for raw in (regular,tournament):
        for r in csv.DictReader(io.StringIO(raw)):
            season=int(r["Season"]); day=int(r["DayNum"])
            start=zero.get(season)
            if not start: continue
            loc=r.get("WLoc","N"); winner=r["WTeamID"]; loser=r["LTeamID"]
            if winner not in names or loser not in names: continue
            if loc=="A": home,away=loser,winner; hs,ascore=int(r["LScore"]),int(r["WScore"])
            else: home,away=winner,loser; hs,ascore=int(r["WScore"]),int(r["LScore"])
            neutral=loc=="N"
            g=Game(str(season)+"-"+str(day)+"-"+winner+"-"+loser,season,start+timedelta(days=day),names[home],names[away],neutral,(hs,ascore))
            games[g.id]=g
    return list(games.values())

def current_schedule(raw, season):
    out=[]
    for r in csv.DictReader(io.StringIO(raw)):
        kickoff=dt(r.get("start_date") or r.get("date"))
        home=r.get("home_location") or r.get("home_display_name")
        away=r.get("away_location") or r.get("away_display_name")
        if not kickoff or not home or not away: continue
        state=str(r.get("status_type_state") or "").lower()
        done=str(r.get("status_type_completed") or "").lower()=="true" or state=="post"
        try: scores=(int(float(r["home_score"])),int(float(r["away_score"]))) if done else None
        except (KeyError,ValueError,TypeError): scores=None
        ident=str(r.get("id") or r.get("game_id") or (kickoff.isoformat()+canon(home)+canon(away)))
        out.append(Game(ident,season,kickoff,home,away,str(r.get("neutral_site","")).lower()=="true",scores))
    return out

def feature_rows(games, now):
    recent=defaultdict(lambda:deque(maxlen=10)); elo=defaultdict(lambda:1500.0); last={}
    finished=sorted((g for g in games if g.scores and g.date+GUARD<=now),key=lambda g:(g.date,g.id))
    j=0
    for g in sorted(games,key=lambda g:(g.date,g.id)):
        cutoff=min(now,g.date)
        while j<len(finished) and finished[j].date+GUARD<=cutoff:
            prev=finished[j]; h,a=canon(prev.home),canon(prev.away); hp,ap=prev.scores
            home_edge=0 if prev.neutral else 3.4
            expected=1/(1+10**((elo[a]-elo[h]-home_edge)/400))
            change=20*((hp>ap)+.5*(hp==ap)-expected)
            elo[h]+=change; elo[a]-=change
            recent[h].append((hp,ap,prev.date)); recent[a].append((ap,hp,prev.date))
            last[h]=last[a]=prev.date; j+=1
        def form(team):
            rows=list(recent[team])
            weights=[0.9**(len(rows)-1-i)*(0.55 if (cutoff-r[2]).days>150 else 1) for i,r in enumerate(rows)]
            def avg(col): return (3*70+sum(w*r[col] for w,r in zip(weights,rows)))/(3+sum(weights))
            rest=min(28,max(2,(g.date-last[team]).days)) if team in last else 10
            return avg(0),avg(1),len(rows),rest
        h,a=canon(g.home),canon(g.away); hf,ha,hn,hr=form(h); af,aa,an,ar=form(a)
        homecourt=0 if g.neutral else 3.3
        margin=0.35*(hf+aa-af-ha)+0.45*(elo[h]-elo[a])/25+homecourt
        total=max(90, min(180,(hf+ha+af+aa)/2))
        yield g,[hf,ha,af,aa,hn,an,hr,ar,elo[h]-elo[a],int(g.neutral),margin,total],(margin,total)

def fit(rows):
    if len(rows)<200: raise ValueError("Not enough historical men's Division I games")
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits
    x=[r[1] for r in rows]; newest=max(r[0].season for r in rows)
    w=[2**((r[0].season-newest)/HALF_LIFE) for r in rows]
    targets=[[r[0].scores[0]-r[0].scores[1] for r in rows],[sum(r[0].scores) for r in rows]]
    models=[]
    with threadpool_limits(limits=2):
        for y in targets:
            ridge=make_pipeline(StandardScaler(),Ridge(alpha=30)).fit(x,y,ridge__sample_weight=w)
            boost=HistGradientBoostingRegressor(max_iter=140,max_leaf_nodes=14,min_samples_leaf=35,l2_regularization=9,learning_rate=.05,random_state=26).fit(x,y,sample_weight=w)
            models.append((ridge,boost))
    return models

def predict(models,rows):
    from threadpoolctl import threadpool_limits
    if not rows:return []
    x=[r[1] for r in rows]
    with threadpool_limits(limits=2):
        return list(zip(*[(.55*a.predict(x)+.45*b.predict(x)).tolist() for a,b in models]))

def scores(raw):
    margin,total=raw; total=max(80,min(190,float(total))); margin=max(-total,min(total,float(margin)))
    return {"home_margin":round(margin,1),"total":round(total,1),"home_points":round((total+margin)/2,1),"away_points":round((total-margin)/2,1)}

def pick(p, lines):
    margin,total=p["home_margin"],p["total"]; spread=lines.get("home_spread"); over=lines.get("total")
    return {"winner":"home" if margin>0 else "away" if margin<0 else None,
            "spread":("home" if margin+spread>0 else "away" if margin+spread<0 else None) if spread is not None else None,
            "total":("over" if total>over else "under" if total<over else None) if over is not None else None}

def namekey(x): return canon(x)
def same(a,b):
    x,y=canon(a),canon(b)
    return bool(x and y and (x==y or x.startswith(y) or y.startswith(x)))
def odds(key):
    if not key:return []
    q=urlencode(dict(regions="us",bookmakers="draftkings",markets="h2h,spreads,totals",oddsFormat="american",dateFormat="iso"))
    data=json.loads(get(ODDS_URL+"?"+q,{"X-API-Key":key}))
    return data if isinstance(data,list) else []

def match_lines(g,events,now):
    rows=[]
    for e in events:
        t=dt(e.get("commence_time"))
        if not t or t<=now or abs(t-g.date)>timedelta(minutes=5):continue
        if not same(e.get("home_team"),g.home) or not same(e.get("away_team"),g.away):continue
        for b in e.get("bookmakers",[]):
            if b.get("key")!="draftkings":continue
            line={}
            for market,field in (("spreads","home_spread"),("totals","total"),("h2h","moneyline")):
                found=[m for m in b.get("markets",[]) if m.get("key")==market]
                if len(found)!=1:continue
                m=found[0]; stamp=dt(m.get("last_update"))
                if not stamp or now-stamp>timedelta(hours=2):continue
                outcomes=m.get("outcomes",[])
                if market=="totals":
                    vals={str(o.get("name","")).lower():o.get("point") for o in outcomes}
                    if vals.get("over")!=vals.get("under") or vals.get("over") is None:continue
                    line[field]=float(vals["over"])
                elif market=="h2h":
                    vals={namekey(o.get("name")):o.get("price") for o in outcomes}
                    home=next((v for k,v in vals.items() if same(k,g.home)),None)
                    away=next((v for k,v in vals.items() if same(k,g.away)),None)
                    if home is not None and away is not None:
                        line.update(home_moneyline=float(home),away_moneyline=float(away))
                else:
                    vals={namekey(o.get("name")):o.get("point") for o in outcomes}
                    home=next((v for k,v in vals.items() if same(k,g.home)),None)
                    if home is not None:line[field]=float(home)
            if line:rows.append((t,line))
    return rows[0][1] if len(rows)==1 else {}

def publish(now):
    fetch=lambda u:get(u)
    hist=historical(fetch(RESULTS_URL),fetch(TOURNEY_URL),fetch(TEAMS_URL),fetch(SEASONS_URL))
    season=now.year+(1 if now.month>=9 else 0)
    live=current_schedule(fetch(SCHEDULE_URL.format(season=season)),season)
    games=hist+live
    rows=list(feature_rows(games,now)); finished=[r for r in rows if r[0].scores and r[0].date+GUARD<=now]
    model=fit(finished); recent=[r for r in rows if r[0].season==season and not r[0].scores and now<r[0].date<=now+timedelta(days=10)]
    try: lines=odds(os.environ.get("PARLAY_API_KEY",""))
    except Exception: lines=[]
    upcoming=[]
    for row,ml in zip(recent,predict(model,recent)):
        g,_,reg=row; market=match_lines(g,lines,now)
        regular,mlscore=scores(reg),scores(ml)
        upcoming.append({"id":g.id,"home":g.home,"away":g.away,"neutral":g.neutral,"kickoff":g.date.isoformat(),"lines":market,"regular":regular,"ml":mlscore,"picks":{"regular":pick(regular,market),"ml":pick(mlscore,market)}})
    oldest=min(g.season for g,_,_ in finished)
    latest=max(g.date for g,_,_ in finished)
    return {"league":"NCAAM","model_version":MODEL_VERSION,"season":season,"generated_at":now.isoformat(),"training_games":len(finished),"training":{"first_season":oldest,"latest_season":max(g.season for g,_,_ in finished),"latest_completed_kickoff":latest.isoformat(),"half_life_seasons":HALF_LIFE},"upcoming":upcoming}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",default=str(OUT))
    args=parser.parse_args()
    now=datetime.now(timezone.utc); data=publish(now)
    path=Path(args.output); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,indent=2)+"\n")
    print(f"NCAAM season {data['season']}: {len(data['upcoming'])} games, {data['training_games']:,} historical games ({data['training']['first_season']}–{data['training']['latest_season']}) -> {path}")
if __name__=="__main__":main()
