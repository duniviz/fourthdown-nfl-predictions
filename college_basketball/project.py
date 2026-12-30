"""Men's college basketball score forecasts using historical game results."""
import argparse, csv, io, json, math, os, re, unicodedata, zlib
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from zipfile import BadZipFile
from urllib.request import Request, urlopen

from live import parlay_budget as budget
from college import market_trial as trial
from college.matchup_context import recent_contexts
from college import simulate as sim
from college.simulation_receipts import preserve as save_simulations
from college_basketball import postseason as post
from college_basketball import scoring_context as sc
from college_basketball import adaptive_markets as adaptive

RESULTS_URL = "https://media.githubusercontent.com/media/Nate-Cheney/March-Machine-Learning-Mania-2026/master/raw_data/MRegularSeasonCompactResults.csv"
TOURNEY_URL = "https://media.githubusercontent.com/media/Nate-Cheney/March-Machine-Learning-Mania-2026/master/raw_data/MNCAATourneyCompactResults.csv"
DETAILED_URL = "https://media.githubusercontent.com/media/Nate-Cheney/March-Machine-Learning-Mania-2026/master/raw_data/MRegularSeasonDetailedResults.csv"
TOURNEY_DETAILED_URL = "https://media.githubusercontent.com/media/Nate-Cheney/March-Machine-Learning-Mania-2026/master/raw_data/MNCAATourneyDetailedResults.csv"
TEAM_BOX_URL = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_mens_college_basketball_team_boxscores/team_box_{season}.csv"
TEAMS_URL = "https://media.githubusercontent.com/media/Nate-Cheney/March-Machine-Learning-Mania-2026/master/raw_data/MTeams.csv"
SEASONS_URL = "https://media.githubusercontent.com/media/Nate-Cheney/March-Machine-Learning-Mania-2026/master/raw_data/MSeasons.csv"
SCHEDULE_URL = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_mens_college_basketball_schedules/mbb_schedule_{season}.csv"
GROUPS_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/groups?limit=100"
ODDS_URL = "https://parlay-api.com/v1/sports/basketball_ncaab/odds"
OUT = Path("data/college-basketball.json")
FIRST_SEASON = 1985
HALF_LIFE = 7
MODEL_VERSION = "ncaam-v3-regular-trank-35"
REGULAR_BASELINE = "rolling-four-factors"
REGULAR_TRANK = "opponent-adjusted-plus-trank-35"
REGULAR_TRANK_MISMATCH = "opponent-adjusted-plus-trank-mismatch-v1"
TRANK_BASE_WEIGHT = .35
TRANK_MISMATCH_START = 15.0
TRANK_MISMATCH_FULL = 20.0
TRANK_HOME_EDGE = 3.3
MAX_TRANK_LAG_DAYS = 2
GUARD = timedelta(hours=8)
LOCK_START = timedelta(minutes=55)
LOCK_END = timedelta(minutes=10)

def get(url, headers=None, timeout=90):
    with urlopen(Request(url, headers=headers or {"User-Agent":"FourthDown/1.0"}), timeout=timeout) as r:
        return r.read().decode("utf-8-sig")

def dt(value):
    try:
        text=str(value).strip()
        try:
            x=datetime.fromisoformat(text.replace("Z","+00:00"))
        except ValueError:
            x=datetime.strptime(text,"%m/%d/%Y").replace(tzinfo=timezone.utc)
        return x.replace(tzinfo=timezone.utc) if x.tzinfo is None else x.astimezone(timezone.utc)
    except (TypeError,ValueError): return None

def canon(value):
    s=unicodedata.normalize("NFKD",str(value or "")).encode("ascii","ignore").decode().lower()
    s=re.sub(r"[^a-z0-9]","",s)
    aliases={"uconn":"connecticut","miami":"miamiflorida","miamifl":"miamiflorida","miamioh":"miamiohio","miamifl":"miamiflorida","olemiss":"mississippi","stjohns":"stjohns"}
    return aliases.get(s,s)

@dataclass(frozen=True)
class Game:
    id:str; season:int; date:datetime; home:str; away:str; neutral:bool; scores:tuple|None; home_id:str|None=None; away_id:str|None=None; home_conference:str=""; away_conference:str=""; postseason_label:str=""

def historical(regular, tournament, teams, seasons):
    names={r["TeamID"]:r["TeamName"] for r in csv.DictReader(io.StringIO(teams))}
    zero={int(r["Season"]):dt(r["DayZero"]) for r in csv.DictReader(io.StringIO(seasons))}
    games={}
    for raw in (regular,tournament):
        for r in csv.DictReader(io.StringIO(raw)):
            season=int(r["Season"]); day=int(r["DayNum"])
            start=zero.get(season)
            if not start: continue
            loc=r.get("WLoc","N"); winner=r["WTeamID"]; loser=r["LTeamID"]
            if winner not in names or loser not in names: continue
            if loc=="A": home,away=loser,winner; hs,ascore=int(r["LScore"]),int(r["WScore"])
            elif loc=="N":
                # Neutral-court orientation must not reveal which team won.
                home,away=sorted((winner,loser),key=lambda team:(not team.isdecimal(),int(team) if team.isdecimal() else team))
                hs,ascore=(int(r["WScore"]),int(r["LScore"])) if home==winner else (int(r["LScore"]),int(r["WScore"]))
            else: home,away=winner,loser; hs,ascore=int(r["WScore"]),int(r["LScore"])
            neutral=loc=="N"
            g=Game(str(season)+"-"+str(day)+"-"+winner+"-"+loser,season,start+timedelta(days=day),names[home],names[away],neutral,(hs,ascore),home,away)
            games[g.id]=g
    return list(games.values())

def load_team_conferences(raw):
    """Build ESPN team ID to conference name mapping from the groups endpoint."""
    try:
        payload=json.loads(raw)
    except (TypeError,ValueError):
        return {}
    out={}
    def visit(group, inherited=""):
        if not isinstance(group,dict): return
        name=str(group.get("name") or inherited).strip()
        for team in group.get("teams",[]) or []:
            if isinstance(team,dict) and team.get("id") and name:
                out[str(team["id"])]=name
        for child in group.get("children",[]) or []:
            visit(child,name)
    for group in payload.get("groups",[]) or []:
        visit(group)
    return out

def current_schedule(raw, season, conferences=None):
    conferences=conferences or {}
    out=[]
    for r in csv.DictReader(io.StringIO(raw)):
        kickoff=dt(r.get("start_date") or r.get("date"))
        home=r.get("home_location") or r.get("home_display_name")
        away=r.get("away_location") or r.get("away_display_name")
        if not kickoff or not home or not away: continue
        label=post.label_for(kickoff,r.get("season_type"),r.get("notes_headline"),r.get("type_id"))
        state=str(r.get("status_type_state") or "").lower()
        completed=str(r.get("status_type_completed") or "").lower()=="true"
        name=str(r.get("status_type_name") or "").upper()
        done=(completed or (state=="post" and name=="STATUS_FINAL")) and name not in {
            "STATUS_CANCELED","STATUS_CANCELLED","STATUS_POSTPONED","STATUS_FORFEIT","STATUS_ABANDONED",
        }
        try: scores=(int(float(r["home_score"])),int(float(r["away_score"]))) if done else None
        except (KeyError,ValueError,TypeError,OverflowError): scores=None
        if scores is not None and not (all(0 <= x <= 250 for x in scores) and scores[0] != scores[1]): scores=None
        ident=str(r.get("id") or r.get("game_id") or (kickoff.isoformat()+canon(home)+canon(away)))
        hid=str(r.get("home_team_id") or r.get("home_id") or "")
        aid=str(r.get("away_team_id") or r.get("away_id") or "")
        if label and (not hid.isdecimal() or not aid.isdecimal() or hid==aid or
                      str(r.get("time_valid") or "").lower()!="true" or
                      name in ("STATUS_CANCELED","STATUS_CANCELLED","STATUS_POSTPONED","STATUS_TBD")):
            continue
        neutral=str(r.get("neutral_site","")).lower()=="true"
        if neutral and hid and aid:
            order=lambda team:(not team.isdecimal(),int(team) if team.isdecimal() else canon(team))
            if order(aid)<order(hid):
                home,away=away,home; hid,aid=aid,hid
                if scores is not None:scores=(scores[1],scores[0])
        out.append(Game(ident,season,kickoff,home,away,neutral,scores,hid or None,aid or None,
                        conferences.get(hid,""),conferences.get(aid,""),label))
    return out

def historical_advanced(regular, tournament):
    """Derive four factors and possessions from the Kaggle detailed box scores (2003+)."""
    out={}
    for raw in (regular,tournament):
        for r in csv.DictReader(io.StringIO(raw)):
            season=int(r["Season"]); day=int(r["DayNum"]); winner=str(r["WTeamID"]); loser=str(r["LTeamID"])
            game_id=f"{season}-{day}-{winner}-{loser}"
            def side(prefix, points, opponent_prefix, opponent_points, team_id):
                getn=lambda key:float(r.get(prefix+key) or 0)
                opp=lambda key:float(r.get(opponent_prefix+key) or 0)
                fga=getn("FGA"); fgm=getn("FGM"); threes=getn("FGM3"); fta=getn("FTA")
                orb=getn("OR"); to=getn("TO"); opp_drb=opp("DR")
                poss=max(1.0,fga+0.44*fta-orb+to)
                opp_poss=max(1.0,opp("FGA")+0.44*opp("FTA")-opp("OR")+opp("TO"))
                return (100*points/poss,100*opponent_points/opp_poss,
                        (fgm+0.5*threes)/max(1,fga),
                        to/max(1,fga+0.44*fta+to),
                        orb/max(1,orb+opp_drb),fta/max(1,fga),(poss+opp_poss)/2)
            try:
                wp,lp=int(r["WScore"]),int(r["LScore"])
                out[(game_id,winner)]=side("W",wp,"L",lp,winner)
                out[(game_id,loser)]=side("L",lp,"W",wp,loser)
            except (KeyError,ValueError,TypeError,ZeroDivisionError):
                continue
    return out


def current_box_advanced(raw):
    """Convert ESPN team boxes into the same four-factor game rows."""
    games=defaultdict(dict)
    for r in csv.DictReader(io.StringIO(raw)):
        gid=str(r.get("game_id") or "")
        tid=str(r.get("team_id") or "")
        oid=str(r.get("opponent_team_id") or "")
        if gid and tid:
            games[gid][tid]=r
    out={}
    def val(r,key):
        try:return float(r.get(key) or 0)
        except (ValueError,TypeError):return 0.0
    for gid,teams in games.items():
        for tid,r in teams.items():
            opp=teams.get(str(r.get("opponent_team_id") or ""))
            if not opp: continue
            fga=val(r,"field_goals_attempted"); fgm=val(r,"field_goals_made")
            threes=val(r,"three_point_field_goals_made"); fta=val(r,"free_throws_attempted")
            orb=val(r,"offensive_rebounds"); to=val(r,"total_turnovers") or val(r,"team_turnovers")
            poss=max(1.0,fga+0.44*fta-orb+to)
            op_fga=val(opp,"field_goals_attempted"); op_fta=val(opp,"free_throws_attempted")
            op_orb=val(opp,"offensive_rebounds"); op_to=val(opp,"total_turnovers") or val(opp,"team_turnovers")
            op_poss=max(1.0,op_fga+0.44*op_fta-op_orb+op_to)
            out[(gid,tid)]=(100*val(r,"team_score")/poss,100*val(opp,"team_score")/op_poss,
                (fgm+0.5*threes)/max(1,fga),to/max(1,fga+0.44*fta+to),
                orb/max(1,orb+val(opp,"defensive_rebounds")),fta/max(1,fga),(poss+op_poss)/2)
    return out


def feature_rows(games, now, advanced=None):
    recent=defaultdict(lambda:deque(maxlen=10)); metric_recent=defaultdict(lambda:deque(maxlen=10)); elo=defaultdict(lambda:1500.0); last={}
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
            if advanced:
                mh=advanced.get((prev.id,prev.home_id)) if prev.home_id else None
                ma=advanced.get((prev.id,prev.away_id)) if prev.away_id else None
                if mh: metric_recent[h].append((mh,prev.date))
                if ma: metric_recent[a].append((ma,prev.date))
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
        def metric_form(team):
            rows=list(metric_recent[team])
            if not rows:return (102.0,102.0,0.49,0.19,0.29,0.32,68.0,0)
            weights=[0.88**(len(rows)-1-i)*(0.55 if (cutoff-r[1]).days>150 else 1) for i,r in enumerate(rows)]
            vals=[]
            for col,prior in enumerate((102.0,102.0,0.49,0.19,0.29,0.32,68.0)):
                vals.append((2*prior+sum(w*r[0][col] for w,r in zip(weights,rows)))/(2+sum(weights)))
            return (*vals,len(rows))
        hm=metric_form(h); am=metric_form(a)
        effective=min(1.0,min(hm[7],am[7])/5)*0.35
        pace=(hm[6]+am[6])/2
        metric_home=(hm[0]+am[1])/2*pace/100
        metric_away=(am[0]+hm[1])/2*pace/100
        if effective:
            margin=(1-effective)*margin+effective*(metric_home-metric_away+homecourt)
            total=(1-effective)*total+effective*(metric_home+metric_away)
        vector=[hf,ha,af,aa,hn,an,hr,ar,elo[h]-elo[a],int(g.neutral),margin,total,*hm,*am]
        yield g,vector,(margin,total)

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
def odds(key, slots=None):
    if not key:return []
    q=urlencode(dict(regions="us",bookmakers="draftkings",markets="h2h,spreads,totals",oddsFormat="american",dateFormat="iso",include="normalized,verification"))
    data, _=budget.request_json(ODDS_URL+"?"+q,key=key,sport="ncaam",kind="game",slots=slots or [])
    if not isinstance(data,list):raise ValueError("Unexpected ParlayAPI payload")
    return data

def match_lines(g,events,now):
    rows=[]
    for e in events:
        t=dt(e.get("commence_time"))
        if not t or t<=now or abs(t-g.date)>timedelta(minutes=5):continue
        normal=same(e.get("home_team"),g.home) and same(e.get("away_team"),g.away)
        reversed_neutral=g.neutral and same(e.get("home_team"),g.away) and same(e.get("away_team"),g.home)
        if normal == reversed_neutral:continue
        for b in e.get("bookmakers",[]):
            if b.get("key")!="draftkings" or b.get("available") is False or b.get("topped_up"):continue
            line={}
            for market,field in (("spreads","home_spread"),("totals","total"),("h2h","moneyline")):
                found=[m for m in b.get("markets",[]) if m.get("key")==market]
                if len(found)!=1:continue
                m=found[0]; stamp=trial.timestamp(m.get("last_update") or m.get("line_changed_at"))
                if not stamp or not now-trial.MAX_QUOTE_AGE<=stamp<=now or m.get("topped_up") or m.get("available") is False:continue
                selections=m.get("outcomes",[])
                if len(selections)!=2 or any(o.get("available") is False or o.get("suspended") for o in selections):continue
                def number(x):
                    try: v=float(x)
                    except (TypeError,ValueError): return None
                    return v if not isinstance(x,bool) and math.isfinite(v) else None
                if market=="totals":
                    vals={str(o.get("name","")).lower():number(o.get("point")) for o in selections}
                    if vals.keys()!={"over","under"} or vals["over"] is None or not 0<vals["over"]<=350 or vals["over"]!=vals["under"]:continue
                    line[field]=vals["over"]
                else:
                    pairs={}
                    for o in selections:
                        home,away=same(o.get("name"),g.home),same(o.get("name"),g.away)
                        if home!=away:pairs["home" if home else "away"]=number(o.get("price" if market=="h2h" else "point"))
                    if pairs.keys()!={"home","away"} or None in pairs.values():continue
                    h,a=pairs["home"],pairs["away"]
                    if market=="h2h":
                        if min(abs(h),abs(a))<100:continue
                        line.update(home_moneyline=h,away_moneyline=a)
                    else:
                        if h!=-a or abs(h)>100:continue
                        line[field]=h
                line[field+"_updated_at"]=stamp.isoformat()
            if line:
                line.update(source="DraftKings via ParlayAPI",observed_at=now.isoformat(),event_id=e.get("id"))
                rows.append(line)
    return rows[0] if len(rows)==1 else {}

def trank_download(url, limit, timeout):
    req = Request(url, headers={"User-Agent": "FourthDown/1.0"})
    with urlopen(req, timeout=timeout) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("T-Rank download exceeds limit")
    return raw


def trank_inputs(season, now):
    """Prefer Torvik's archive; fall back to dated upstream CSV copies, never same-day."""
    from tools.ncaam_external_ratings import (ARCHIVE, DAILY_MIRROR, MAX_ARCHIVE_BYTES,
                                               MAX_DAILY_BYTES, read_bundle, read_daily_mirror)
    local_day = now.astimezone(ZoneInfo("America/Chicago")).date()
    prior = [local_day - timedelta(days=i) for i in range(1, MAX_TRANK_LAG_DAYS + 1)]
    acceptable = {day.strftime("%Y%m%d") for day in prior}
    errors = (OSError, ValueError, BadZipFile, EOFError, zlib.error)

    def load(label, parse):
        try:
            ratings = parse()
        except errors as exc:
            reason = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
            print(f"T-Rank {label}: unavailable ({reason})")
            return {}
        date_counts = {day: sum(key[0] == day for key in ratings) for day in sorted(acceptable)}
        print(f"T-Rank {label}: eligible teams by date {date_counts}")
        return ratings

    ratings = load("official bundle", lambda: read_bundle(
        trank_download(ARCHIVE.format(year=season), MAX_ARCHIVE_BYTES, 15), acceptable))
    if not ratings:
        # Public copies of the original Torvik rows, not a different model or end-of-season rankings.
        for day in prior:
            ratings.update(load(f"Bill Mill mirror {day}", lambda: read_daily_mirror(trank_download(
                DAILY_MIRROR.format(year=season, date=day.isoformat()), MAX_DAILY_BYTES, 8),
                day.strftime("%Y%m%d"))))
    if not ratings:
        print("T-Rank: no eligible prior snapshot; using baseline Regular")
    return ratings, sorted({key[0] for key in ratings}, reverse=True)


def trank_margin_weight(torvik_margin, neutral):
    """Ramp on the neutral-floor efficiency gap, not the market or rank number."""
    neutral_gap=abs(torvik_margin-(0 if neutral else TRANK_HOME_EDGE))
    ramp=max(0.,min(1.,(neutral_gap-TRANK_MISMATCH_START)/(TRANK_MISMATCH_FULL-TRANK_MISMATCH_START)))
    return TRANK_BASE_WEIGHT+(1.-TRANK_BASE_WEIGHT)*ramp


def regular_forecast(game, base, opponent, ratings, dates, now, *, mismatch_margin=False):
    """Use dated Torvik ratings for Regular; optionally adapt only the margin."""
    from tools.ncaa_opponent_study import combine
    from tools.ncaam_external_ratings import name_key,rating_projection
    cutoff=min(now,game.date).astimezone(ZoneInfo("America/Chicago")).date()
    if game.date<=now or opponent is None:
        return base,{"source":REGULAR_BASELINE}
    h,a=name_key(game.home),name_key(game.away)
    if not h or not a or h==a:
        return base,{"source":REGULAR_BASELINE}
    for day in dates:
        try:
            age=(cutoff-datetime.strptime(day,"%Y%m%d").date()).days
        except ValueError:
            continue
        if not 1<=age<=MAX_TRANK_LAG_DAYS:
            continue
        home,away=ratings.get((day,h)),ratings.get((day,a))
        if home and away:
            adjusted,weight=opponent
            own=combine(base,adjusted,weight)
            torvik=rating_projection(home,away,game.neutral)
            value=combine(own,torvik,TRANK_BASE_WEIGHT)
            meta={"source":REGULAR_TRANK,"ratings_date":day,"trank_weight":TRANK_BASE_WEIGHT}
            margin_weight=trank_margin_weight(torvik[0],game.neutral) if mismatch_margin else TRANK_BASE_WEIGHT
            if margin_weight>TRANK_BASE_WEIGHT:
                value=(own[0]*(1-margin_weight)+torvik[0]*margin_weight,value[1])
                meta.update(source=REGULAR_TRANK_MISMATCH,trank_margin_weight=round(margin_weight,4))
            return value,meta
    return base,{"source":REGULAR_BASELINE}


def publish(now, live=None, records=None, clock=None, display=None, previous_policy=None):
    fetch=lambda u:get(u)
    teams_raw=fetch(TEAMS_URL)
    hist=historical(fetch(RESULTS_URL),fetch(TOURNEY_URL),teams_raw,fetch(SEASONS_URL))
    season=now.year+(1 if now.month>=9 else 0)
    try: conferences=load_team_conferences(fetch(GROUPS_URL))
    except (OSError,ValueError) as exc:
        print(f"Basketball conference labels unavailable ({type(exc).__name__})")
        conferences={}
    if live is None:
        live=current_schedule(fetch(SCHEDULE_URL.format(season=season)),season)
    from dataclasses import replace
    live=[replace(g,home_conference=conferences.get(g.home_id,g.home_conference),
                  away_conference=conferences.get(g.away_id,g.away_conference)) for g in live]
    try:
        detailed,tourney_detailed=fetch(DETAILED_URL),fetch(TOURNEY_DETAILED_URL)
        advanced=historical_advanced(detailed,tourney_detailed)
    except (OSError,ValueError,KeyError) as exc:
        print(f"Historical basketball box scores unavailable ({type(exc).__name__})")
        advanced={}
        detailed=tourney_detailed=""
    current_boxes=""
    try:
        current_boxes=fetch(TEAM_BOX_URL.format(season=season))
        advanced.update(current_box_advanced(current_boxes))
    except (OSError,ValueError) as exc: print(f"Current basketball box scores unavailable ({type(exc).__name__})")
    games=hist+live
    rows=list(feature_rows(games,now,advanced)); finished=[r for r in rows if r[0].scores and r[0].date+GUARD<=now]
    model=fit(finished); recent=[r for r in rows if r[0].season==season and post.on_slate(r[0],now)]
    context_totals={}
    context_enabled=os.environ.get("FOURTHDOWN_NCAAM_SCORING_CONTEXT","").strip().lower() not in {"off","false","0"}
    if context_enabled and recent and detailed and tourney_detailed and current_boxes:
        try:
            profiles=sc.mbb_profiles(detailed,tourney_detailed)
            current_profiles=sc.mbb_espn_profiles(current_boxes)
            if profiles and current_profiles:
                profiles.update(current_profiles)
                augmented,contexts=sc.augment(rows,profiles,now,GUARD)
                train_rows=[r for r in augmented if r[0].scores and r[0].date+GUARD<=now]
                eligible_ids={r[0].id for r in recent if contexts[r[0].id] is not None}
                requested=[r for r in augmented if r[0].id in eligible_ids]
                if requested and sum(contexts[r[0].id] is not None for r in train_rows)>=200:
                    challenger=sc.fit_total(train_rows,HALF_LIFE)
                    context_totals={r[0].id:t for r,t in zip(requested,sc.predict_total(challenger,requested),strict=True)
                                    if math.isfinite(t)}
        except (KeyError,ValueError,TypeError,ArithmeticError) as exc:
            # Preserve the incumbent rather than publishing a partially formed forecast.
            print(f"NCAAM scoring context unavailable ({type(exc).__name__})")
            context_totals={}
    print(f"NCAAM opponent-adjusted scoring totals: {len(context_totals)}/{len(recent)} upcoming games")
    ratings,dates=trank_inputs(season,now) if recent else ({},[])
    opponent={}
    if ratings:
        from tools.ncaa_opponent_study import opponent_rows
        slate_ids={r[0].id for r in recent}
        opponent={g.id:(estimate,weight) for g,_,estimate,weight in opponent_rows(games,now,"basketball",advanced)
                  if g.id in slate_ids}
    key=os.environ.get("PARLAY_API_KEY","")
    state="not_requested" if key else "missing_key"
    lines=[]
    slots=budget.college_slots(live,clock() if clock else now,lambda g:g.date,records or {})
    if key and slots:
        try:
            lines=odds(key,slots)
            state="checked"
        except budget.BudgetDenied as e:
            state="budget_skipped"
            print(f"NCAAM DraftKings refresh skipped: {e}")
        except (OSError,ValueError):
            state="unavailable"
    observed=clock() if clock else now
    recent_scores = recent_contexts(live, [g for g, _, _ in recent], now, GUARD,
                                    kickoff=lambda g: g.date, source="Completed ESPN college basketball schedule games")
    upcoming=[]
    mismatch_margin=os.environ.get("FOURTHDOWN_NCAAM_TRANK_MISMATCH","").strip().lower() not in {"off","false","0"}
    for row,ml in zip(recent,predict(model,recent)):
        g,vector,reg=row; market=match_lines(g,lines,observed)
        regular_score,regular_input=regular_forecast(g,reg,opponent.get(g.id),ratings,dates,now,mismatch_margin=mismatch_margin)
        regular,mlscore=scores(regular_score),scores(ml)
        ml_extra={}
        new_total=context_totals.get(g.id)
        if new_total is not None and 80<=new_total<=190 and new_total>=abs(mlscore["home_margin"]):
            candidate=scores((ml[0],new_total))
            if candidate["home_margin"]==mlscore["home_margin"]:
                ml_extra={"ml_variant":"scoring_context_total_v1","ml_simulation_reference_total":mlscore["total"]}
                mlscore=candidate
        def display_stats(offset):
            x=vector[offset:offset+7]; n=vector[offset+7]
            return {"off_efficiency":round(x[0],1),"def_efficiency":round(x[1],1),
                    "efg_pct":round(x[2]*100,1),"turnover_pct":round(x[3]*100,1),
                    "off_rebound_pct":round(x[4]*100,1),"free_throw_rate":round(x[5]*100,1),
                    "pace":round(x[6],1),"games":int(n)}
        upcoming.append({"id":g.id,"home":g.home,"away":g.away,"home_conference":g.home_conference,"away_conference":g.away_conference,"neutral":g.neutral,"postseason_label":g.postseason_label,"kickoff":g.date.isoformat(),"lines":market,"regular":regular,"ml":mlscore,"regular_input":regular_input,
                         **ml_extra,"advanced":{"home":display_stats(12),"away":display_stats(20)},
                         **({"matchup_context":recent_scores[g.id]} if g.id in recent_scores else {}),
                         "picks":{"regular":pick(regular,market),"ml":pick(mlscore,market)}})
    upcoming=[r for r in upcoming if dt(r["kickoff"])>observed]
    # One sportsbook event cannot validate two schedule rows.
    from collections import Counter
    links=Counter(r["lines"].get("event_id") for r in upcoming)
    for row in upcoming:
        if row["lines"] and links[row["lines"].get("event_id")]>1:
            row["lines"]={}
            row["picks"]={m:pick(row[m],{}) for m in ("regular","ml")}
    games_by_id={g.id:g for g in live}
    policy = None
    enabled = os.environ.get("FOURTHDOWN_NCAAM_WEEKLY_MARKETS", "").strip().lower() not in {"off","false","0"}
    if enabled and records is not None:
        # Grade newly available finals before the first weekly fit; no new lock yet.
        trial.capture(records, [], live, observed, lambda g:g.date, clock)
        try:
            policy = adaptive.prepare(records, previous_policy, observed, season)
            for row in upcoming:
                learned = adaptive.recommend(row, records.get(row["id"]), games_by_id[row["id"]], policy, observed)
                if learned:
                    row["ml_learned"] = learned
        except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
            print(f"NCAAM weekly learner unavailable ({type(exc).__name__})")
            policy = None
            for row in upcoming:
                row.pop("ml_learned", None)
    summary=trial.capture(records if records is not None else {},upcoming,live,observed,lambda g:g.date,clock)
    learned_report = adaptive.summarize(records or {})
    for row in upcoming:
        fallback=(display or {}).get(row["id"],{})
        stamp=trial.timestamp(fallback.get("observed_at"))
        if row["postseason_label"] and not row["lines"] and fallback.get("display_only") is True and stamp and observed-trial.MAX_QUOTE_AGE<=stamp<=observed:
            row["display_lines"]=fallback
            row["picks"]={m:pick(row[m],fallback) for m in ("regular","ml")}
        elif not row["lines"]:
            g=games_by_id[row["id"]]
            saved=trial.saved_display_quote((records or {}).get(g.id),g,g.date,observed)
            if saved:
                row["display_lines"]=saved
                row["picks"]={m:pick(row[m],saved) for m in ("regular","ml")}
    verified_coverage={**trial.coverage(upcoming,lines,state),
                       "postseason_projections":sum(bool(r["postseason_label"]) for r in upcoming),
                       "espn_display_only":sum(r.get("display_lines",{}).get("source")=="DraftKings via ESPN" for r in upcoming),
                       "saved_display_only":sum(r.get("display_lines",{}).get("source")=="DraftKings last saved quote" for r in upcoming)}
    print("Basketball DraftKings refresh: "+json.dumps(verified_coverage))
    active=sum(r["regular_input"]["source"] in {REGULAR_TRANK,REGULAR_TRANK_MISMATCH} for r in upcoming)
    adjusted=sum(r["regular_input"]["source"]==REGULAR_TRANK_MISMATCH for r in upcoming)
    print(f"T-Rank: {active}/{len(upcoming)} Regular matchups; {adjusted} use the mismatch margin adjustment")
    oldest=min(g.season for g,_,_ in finished)
    latest=max(g.date for g,_,_ in finished)
    return {"league":"NCAAM","model_version":MODEL_VERSION,"adaptive_ml":{"enabled":enabled,"policy":policy,"results":learned_report,"weekly_results":adaptive.weekly_results(records or {}),"active_games":sum(bool(r.get("ml_learned")) for r in upcoming)},"market_trial":summary,"odds_coverage":verified_coverage,"training_inputs":{"trank_regular_games":active,"trank_mismatch_margin_games":adjusted,"scoring_context_total_games":sum(row.get("ml_variant")=="scoring_context_total_v1" for row in upcoming)},"season":season,"generated_at":now.isoformat(),"training_games":len(finished),"training":{"first_season":oldest,"latest_season":max(g.season for g,_,_ in finished),"latest_completed_kickoff":latest.isoformat(),"half_life_seasons":HALF_LIFE},"upcoming":upcoming}

def weekday_odds_refresh_due(now, prior):
    """Refresh once in the weekday afternoon, even without a due tipoff."""
    local = now.astimezone(ZoneInfo("America/Chicago"))
    start = local.replace(hour=15, minute=15, second=0, microsecond=0)
    end = local.replace(hour=17, minute=45, second=0, microsecond=0)
    return local.weekday() < 5 and start <= local < end and (
        prior is None or prior < start
    )

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",default=str(OUT))
    parser.add_argument("--scheduled",action="store_true")
    args=parser.parse_args()
    clock=lambda:datetime.now(timezone.utc)
    now=clock()
    season=now.year+(1 if now.month>=9 else 0)
    path=Path(args.output)
    archive=trial.archive(path,season,OUT)
    saved=trial.read(archive)
    records=saved.get("records",{})
    if args.scheduled and now.month in (5,6,7,8,9,10):
        print("NCAAM is outside its usual playing months")
        return
    live=current_schedule(get(SCHEDULE_URL.format(season=season)),season)
    prior=trial.timestamp(trial.read(path).get("generated_at"))
    snapshots=[]
    if post.tournament_window(now):
        snapshots=post.load_snapshots(season,now,lambda url:get(url,timeout=12),clock,False)
        live,_=post.supplement(live,snapshots,season,now,Game,dt)
    if args.scheduled and prior and now-prior<timedelta(hours=5,minutes=45) and not (
            weekday_odds_refresh_due(now, prior)
            or trial.picks_due(live,records,now,lambda g:g.date,include_early=False)
            or trial.finals_due(live,records,lambda g:g.date)):
        print("No NCAAM capture, final or regular refresh due")
        return
    display={}
    if post.tournament_window(now):
        snapshots.extend(post.load_snapshots(season,now,lambda url:get(url,timeout=12),clock,True))
        live,display=post.supplement(live,snapshots,season,now,Game,dt)
    data=publish(now,live,records,clock,display,saved.get("adaptive_policy"))
    sim.attach(data)
    if records or saved:
        save_simulations(data,records,now,clock())
        trial.write(archive,{"season":season,"records":records,"adaptive_policy":data["adaptive_ml"]["policy"] or saved.get("adaptive_policy")})
    trial.write(path,data)
    print(f"NCAAM season {data['season']}: {len(data['upcoming'])} games, {data['training_games']:,} historical games ({data['training']['first_season']}–{data['training']['latest_season']}) -> {path}")
if __name__=="__main__":main()
