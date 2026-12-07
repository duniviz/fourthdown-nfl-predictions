"""Read-only college challenger study using time-ordered ratings and paired holdouts."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import mean

from college import project as fbs
from college_basketball import project as mbb

SPORTS = ("football", "basketball")
MARKETS = ("winner", "spread", "total")
MODELS = ("regular", "regular_adjusted", "ml", "ml_adjusted")
HOLDOUT = {"football": (2023, 2024, 2025), "basketball": (2024, 2025, 2026)}


@dataclass
class Rating:
    attack: float = 0
    defense: float = 0  # positive means allowing more points
    season: int = 0
    games: float = 0


class Adjusted:
    """Track attack and defense separately, settling games in pregame-safe order."""

    def __init__(self, center, home_edge, clip, step, retention=.60):
        self.center = center
        self.home_edge = home_edge
        self.clip = clip
        self.step = step
        self.retention = retention
        self.ratings = defaultdict(Rating)

    def prior(self, team, season):
        r = self.ratings.get(team, Rating())
        decay = self.retention ** max(0, season-r.season) if r.season else 0
        return Rating(r.attack*decay, r.defense*decay, season, r.games*decay)

    def expected(self, h, a, neutral):
        edge = 0 if neutral else self.home_edge
        return (self.center+h.attack+a.defense+edge/2,
                self.center+a.attack+h.defense-edge/2)

    def update(self, home, away, season, neutral, points):
        h, a = self.prior(home, season), self.prior(away, season)
        ph, pa = self.expected(h, a, neutral)
        rh, ra = (max(-self.clip, min(self.clip, observed-predicted))
                  for observed, predicted in zip(points, (ph, pa)))
        h.attack += self.step*rh
        a.defense += self.step*rh
        a.attack += self.step*ra
        h.defense += self.step*ra
        h.games += 1
        a.games += 1
        self.ratings[home], self.ratings[away] = h, a


def game_time(g):
    return g.time if hasattr(g, "time") else g.date


def teams(g, sport):
    return ((g.home_id, g.away_id) if sport=="football"
            else (mbb.canon(g.home), mbb.canon(g.away)))


def opponent_rows(games, now, sport, metrics=None):
    hoops = sport == "basketball"
    guard = mbb.GUARD if hoops else fbs.FINAL_GUARD
    score = Adjusted(70, 3.3, 35, .065) if hoops else Adjusted(27, 2.4, 35, .075)
    efficiency = Adjusted(102, 4.8, 48, .060) if hoops else None
    pace_state = {}
    metrics = metrics or {}
    ordered = sorted(games, key=lambda g:(game_time(g), g.id))
    finals = [g for g in ordered if g.scores is not None and game_time(g)+guard<=now]
    j = 0
    for g in ordered:
        cutoff = min(now, game_time(g))
        while j<len(finals) and game_time(finals[j])+guard<=cutoff:
            prev=finals[j]
            h,a=teams(prev, sport)
            if h and a and h!=a:
                score.update(h,a,prev.season,prev.neutral,prev.scores)
                if efficiency:
                    mh=metrics.get((prev.id,prev.home_id))
                    ma=metrics.get((prev.id,prev.away_id))
                    if mh and ma:
                        pace=(mh[6]+ma[6])/2
                        if 45<=pace<=115:
                            efficiency.update(h,a,prev.season,prev.neutral,(mh[0],ma[0]))
                            for team in (h,a):
                                prior=pace_prior(pace_state,team,prev.season)
                                pace_state[team]=(prior*.88+pace*.12,prev.season)
            j+=1
        h,a=teams(g,sport)
        hr,ar=score.prior(h,g.season),score.prior(a,g.season)
        ph,pa=score.expected(hr,ar,g.neutral)
        adjusted=(ph-pa,ph+pa)
        vector=[hr.attack,hr.defense,ar.attack,ar.defense,
                min(hr.games,20),min(ar.games,20),*adjusted]
        if efficiency:
            eh,ea=efficiency.prior(h,g.season),efficiency.prior(a,g.season)
            pace=(pace_prior(pace_state,h,g.season)+pace_prior(pace_state,a,g.season))/2
            pt_h,pt_a=(p*pace/100 for p in efficiency.expected(eh,ea,g.neutral))
            eligible=min(1.0,min(eh.games,ea.games)/8)
            scored=(pt_h-pt_a,pt_h+pt_a)
            vector.extend([eh.attack,eh.defense,ea.attack,ea.defense,pace,
                           min(eh.games,20),min(ea.games,20),*scored])
            adjusted=tuple(b*(1-.55*eligible)+c*.55*eligible for b,c in zip(adjusted,scored))
        reliability=min(1.0,min(hr.games,ar.games)/8)
        yield g,vector,adjusted,.35*reliability


def pace_prior(state,team,season):
    v,old=state.get(team,(68,season))
    return 68+(v-68)*.60**max(0,season-old)


def combine(regular, opponent, strength):
    return tuple(a*(1-strength)+b*strength for a,b in zip(regular,opponent))


def line_index(records):
    """Accept the matched game's recorded DK lines, never infer missing lines."""
    index = {}
    for row in records:
        key=(row.get("sport"),str(row.get("game_id")))
        if key[0] not in SPORTS or not key[1] or key[1]=="None":
            raise ValueError("Each lock needs a valid sport and game_id")
        if key in index:
            raise ValueError(f"Duplicate market lock for {key}")
        index[key]=row
    return index


def valid_lines(sport,g,index):
    row=index.get((sport,str(g.id)),{})
    snap=fbs.stamp(row.get("captured_at"))
    observed=fbs.stamp(row.get("observed_at"))
    kickoff=fbs.stamp(row.get("kickoff"))
    if (row.get("bookmaker")!="draftkings" or not(snap and observed and kickoff)
            or kickoff!=game_time(g) or not (observed<=snap<kickoff)
            or not (fbs.LOCK_END<=kickoff-snap<=fbs.LOCK_START)
            or not (snap-observed<=fbs.MAX_QUOTE_AGE)):
        return {}
    values={key:fbs.number(row.get(key)) for key in ("home_spread","total")}
    return {key:val for key,val in values.items() if val is not None
            and ((key=="home_spread" and abs(val)<=100) or (key=="total" and 0<val<=300))}


def market_result(market, margin, total, hm, ht, lines):
    if market=="winner":
        p,a=margin,hm
    elif market=="spread" and "home_spread" in lines:
        p,a=margin+lines["home_spread"],hm+lines["home_spread"]
    elif market=="total" and "total" in lines:
        p,a=total-lines["total"],ht-lines["total"]
    else:
        return "unavailable"
    return ("push" if abs(a)<1e-9 else "no_pick" if abs(p)<1e-9 else
            "hit" if (p>0)==(a>0) else "miss")


def pair_data(rows, predictions, sport, locks):
    counts = {market: Counter() for market in MARKETS}
    errors = {name:[[],[]] for name in MODELS}
    for (g,_,_), values in zip(rows,predictions,strict=True):
        margin,total=g.scores[0]-g.scores[1],sum(g.scores)
        lines=valid_lines(sport,g,locks)
        for name,p in values.items():
            errors[name][0].append(abs(p[0]-margin))
            errors[name][1].append(abs(p[1]-total))
        for market in MARKETS:
            c=counts[market]
            for baseline,challenger in (("regular","regular_adjusted"),("ml","ml_adjusted")):
                a,b=(market_result(market,*values[name],margin,total,lines) for name in (baseline,challenger))
                prefix=baseline+":"
                if a in ("hit","miss") and b in ("hit","miss"):
                    c[prefix+"paired"]+=1
                    c[prefix+"current_hits"]+=a=="hit"
                    c[prefix+"challenger_hits"]+=b=="hit"
                    c[prefix+"challenger_only"]+=b=="hit" and a=="miss"
                    c[prefix+"current_only"]+=a=="hit" and b=="miss"
                else:
                    c[prefix+("unavailable" if a=="unavailable" else "push" if a==b=="push" else "no_pick")]+=1
    return {"markets":{k:dict(v) for k,v in counts.items()},
            "mae":{name:{"margin":round(mean(m),3),"total":round(mean(t),3)} for name,(m,t) in errors.items()}}


def study(sport,games,metrics,now,years,locks):
    base = mbb if sport=="basketball" else fbs
    baseline_rows=(base.feature_rows if sport=="basketball" else base.features)(games,now,metrics)
    paired = zip(baseline_rows,opponent_rows(games,now,sport,metrics),strict=True)
    guard=mbb.GUARD if sport=="basketball" else fbs.FINAL_GUARD
    items=[]
    for (g,x,b),(g2,extra,value,weight) in paired:
        if g is not g2: raise ValueError("Unaligned matchups")
        if g.scores is None or game_time(g)+guard>now:continue
        items.append(((g,x,b),(g,[*x,*extra],combine(b,value,weight))))
    fit=mbb.fit if sport=="basketball" else fbs.train
    out={}
    for year in years:
        train=[x for x in items if x[0][0].season<year]
        test=[x for x in items if x[0][0].season==year]
        if len(test)<300: raise ValueError(f"{sport} holdout {year} lacks games: {len(test)}")
        tr0,tr1=map(list,zip(*train,strict=True))
        te0,te1=map(list,zip(*test,strict=True))
        ml=base.predict(fit(tr0),te0)
        ml_adjusted=base.predict(fit(tr1),te1)
        assembler=mbb.scores if sport=="basketball" else fbs.prediction
        def pair(raw):
            row=assembler(raw)
            return row["home_margin"],row["total"]
        values=[dict(zip(MODELS,map(pair,(a[2],b[2],c,d)),strict=True))
                  for a,b,c,d in zip(te0,te1,ml,ml_adjusted,strict=True)]
        out[str(year)]={"training_games":len(train),"tested_games":len(test),
                        **pair_data(te0,values,sport,locks)}
    return out


class Inputs:
    def __init__(self,cache,offline=False):
        self.cache=cache
        self.offline=offline
        self.digests={}

    def fetch(self,key,url):
        path=self.cache/key
        if path.is_file():
            text=path.read_text()
        elif not self.offline:
            text=fbs.get(url)
            tmp=path.with_suffix(".tmp")
            tmp.write_text(text)
            tmp.replace(path)
        else:
            raise FileNotFoundError(path)
        if not text.strip():raise ValueError(f"Empty archive {key}")
        self.digests[key]=hashlib.sha256(text.encode()).hexdigest()
        return text


def load_fbs(inputs,last):
    with ThreadPoolExecutor(8) as pool:
        def schedule(year):
            return fbs.load_games(inputs.fetch(f"fbs-schedule-{year}",fbs.SCHEDULE.format(season=year)),year)
        games=[g for rows in pool.map(schedule,range(fbs.FIRST_SEASON,last+1)) for g in rows]
    if len({g.id for g in games})!=len(games):raise ValueError("Duplicate FBS game ID")
    # Same data transformation as the live FBS model, but share the checksummed cache.
    from unittest.mock import patch
    def advanced_fetch(url):
        year=int(url.rsplit("_",1)[-1].split(".")[0])
        return inputs.fetch(f"fbs-metrics-{year}",url)
    with patch.object(fbs,"get",advanced_fetch):
        metrics=fbs.load_advanced(range(2014,last+1))
    return games,metrics


def load_mbb(inputs,last):
    def read(key):return inputs.fetch(key.lower(),getattr(mbb,key+"_URL"))
    with ThreadPoolExecutor(6) as p:
        compact,tourney,teams,seasons,detailed,tourney_detailed=p.map(
            read,("RESULTS","TOURNEY","TEAMS","SEASONS","DETAILED","TOURNEY_DETAILED"))
    games=[g for g in mbb.historical(compact,tourney,teams,seasons) if g.season<=last]
    return games,mbb.historical_advanced(detailed,tourney_detailed)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sport",choices=(*SPORTS,"both"),default="both")
    parser.add_argument("--cache",type=Path,default=Path("/tmp/fd-ncaa-study-cache"))
    parser.add_argument("--offline",action="store_true")
    parser.add_argument("--holdouts",type=int,nargs="+")
    parser.add_argument("--lines",type=Path,help="Optional JSON array of verified pregame DraftKings snapshots")
    parser.add_argument("--output",type=Path,default=Path("/tmp/ncaa-opponent-study.json"))
    args=parser.parse_args()
    args.cache.mkdir(parents=True,exist_ok=True)
    locks=line_index(json.loads(args.lines.read_text()) if args.lines else [])
    inputs=Inputs(args.cache,args.offline)
    now=datetime.now(timezone.utc)
    report={"schema_version":1,"design":"separate attack and defense; only prior final games",
            "production_changes":False,"report_type":"research","sports":{}}
    for sport in SPORTS if args.sport=="both" else [args.sport]:
        years=args.holdouts or HOLDOUT[sport]
        games,metrics=(load_fbs if sport=="football" else load_mbb)(inputs,max(years))
        if not metrics:raise ValueError(f"No advanced metrics to reproduce the {sport} baseline")
        report["sports"][sport]={"game_rows":len(games),"advanced_rows":len(metrics),
                                 "holdouts":study(sport,games,metrics,now,years,locks)}
    report["archive_sha256"]=dict(sorted(inputs.digests.items()))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report["sports"],indent=2))


if __name__=="__main__":
    main()
