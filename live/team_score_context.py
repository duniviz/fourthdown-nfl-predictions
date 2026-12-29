"""Bounded team-score context overlay for Regular player projections.

Coefficients fit on 2016–25 completed prior-week team histories, variant/strength
selected on 2023; 2024–26 holdout replay documented in Dev Lab. No automatic
retraining/promotions or selected ML candidate rewrites. Future unlocked only.
"""
import copy
import json
import math
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

VERSION = "team-score-link-v1"
ACTIVE = frozenset(("passing_yards","attempts","completions","passing_tds",
                    "receiving_yards","receptions","anytime_td"))
FIELDS = ("passing_yards","attempts","completions","passing_tds","interceptions",
          "rushing_yards","carries","rushing_tds","receiving_yards","receptions","receiving_tds","targets")
COUNT_MARKETS={"player_pass_attempts":"attempts","player_pass_completions":"completions","player_receptions":"receptions"}
WEIGHTS=Path(__file__).with_name("team_score_context_weights.json")


def stamp(x):
    try:
        d=datetime.fromisoformat(str(x).replace("Z","+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (TypeError,ValueError):
        return None


def number(x):
    try:
        if x is None or x=="" or isinstance(x,bool):return None
        x=float(x)
        return x if math.isfinite(x) else None
    except (TypeError,ValueError):
        return None


def team(x):
    x=str(x or "").upper()
    return {"JAC":"JAX","LAR":"LA","WSH":"WAS"}.get(x,x)


def game_time(row):
    try:
        return datetime.fromisoformat(str(row["gameday"])+"T"+str(row["gametime"])).replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
    except (KeyError,ValueError,TypeError):
        return None


def load_weights(path=WEIGHTS):
    try:
        d=json.loads(path.read_text())
        if d.get("version")!=VERSION or d.get("schema_version")!=1 or set(d.get("coefficients",{}))!=ACTIVE:
            return {}
        return d
    except (OSError,ValueError,TypeError):
        return {}


def preview_forecast(root,now):
    """Use the same approved final-score overlays in memory, never write games.

    Count generation gets a final published forecast; on that path the
    already-applied calibrations safely no-op. Missing inputs retain baseline.
    """
    try:
        data=json.loads((root/"live-v2.json").read_text())
        locks=json.loads((root/"game-official-pregame-locks.json").read_text())["records"]
    except (OSError,ValueError,KeyError):
        return {},[]
    from live.publish_regular_margin import apply as apply_margin
    from live.publish_regular_total import apply as apply_total
    from live.publish_regular_qbr import apply as apply_qbr
    if not stamp(data.get("generated_at_utc")) or stamp(data.get("generated_at_utc"))>now:
        return {},locks
    data=copy.deepcopy(data)
    try:
        # The PPP study was approved for team totals only. Preserve the
        # incumbent team score context used by player models on both the
        # early forecast and the later count-prop publication paths.
        from live.publish_regular_ppp import unshift as unshift_ppp
        for game in data.get("games",[]):
            if game.get("regular_ppp_calibration") is not None:
                total,home,away,_=unshift_ppp(game)
                game.update(projected_total=total,projected_home_score=home,projected_away_score=away)
                game.pop("regular_ppp_calibration",None)
        apply_margin(data,{"games":[]},locks,now,os.environ.get("FOURTHDOWN_REGULAR_MARGIN_WEIGHTING")!="off")
        if os.environ.get("FOURTHDOWN_REGULAR_TOTAL_CALIBRATION")!="off":
            finals=json.loads((root/"game-official-results.json").read_text())["rows"]
            quotes=json.loads((root/"dk-game-odds.json").read_text())["games"]
            apply_total(data,{"games":[]},locks,finals,quotes,now)
        apply_qbr(data,{"games":[]},locks,now)
    except (OSError,ValueError,KeyError,TypeError):
        # No speculative projection correction if a source cannot be validated.
        return {},locks
    return data,locks


def history(schedule,rows,season,week,now):
    """Aggregate exactly matched, completed prior-week team games; no target stats."""
    eligible={}
    for g in schedule:
        try:
            if g.get("game_type")!="REG" or int(g["season"])!=season or int(g["week"])>=week:continue
            kick=game_time(g);h,a=team(g.get("home_team")),team(g.get("away_team"))
            hp,ap=number(g.get("home_score")),number(g.get("away_score"))
            if not kick or kick+timedelta(hours=6)>now or not h or not a or hp is None or ap is None:continue
            eligible[str(g["game_id"])]=(int(g["week"]),kick,h,a,hp,ap)
        except (KeyError,ValueError,TypeError):continue
    sums=defaultdict(lambda:{k:0. for k in FIELDS});coverage=Counter();selected=[];duplicates=Counter()
    for row in rows:
        gid=str(row.get("game_id") or "");g=eligible.get(gid);t=team(row.get("team") or row.get("recent_team"))
        pid=str(row.get("player_id") or "")
        if not g or not pid or t not in g[2:4]:continue
        if row.get("season_type") not in ("REG","2",2):continue
        if any(k not in row and not (k=="interceptions" and "passing_interceptions" in row) for k in FIELDS):continue
        key=(gid,t,pid);duplicates[key]+=1;selected.append((key,row))
    for (gid,t,pid),row in selected:
        if duplicates[gid,t,pid]!=1:continue
        coverage[(gid,t)]+=1
        for k in FIELDS:
            x=number(row.get(k,row.get("passing_interceptions") if k=="interceptions" else None))
            sums[gid,t][k]+=max(0.,x or 0.)
    offense=defaultdict(list);defense=defaultdict(list)
    for gid,(w,kick,h,a,hp,ap) in sorted(eligible.items(),key=lambda x:(x[1][0],x[1][1],x[0])):
        if (gid,h) not in sums or (gid,a) not in sums:continue
        if any(coverage[gid,t]<9 or not all(5<=sums[gid,t][k]<=cap for k,cap in (("attempts",80),("carries",65),("targets",85))) for t in (h,a)):continue
        for t,o,pts,opppts in ((h,a,hp,ap),(a,h,ap,hp)):
            x=sums[gid,t].copy();ov=sums[gid,o].copy()
            for v in (x,ov):v["offensive_tds"]=v["passing_tds"]+v["rushing_tds"]
            x["points"]=pts;ov["points"]=opppts
            offense[t].append(x);defense[t].append(ov)
    return offense,defense


def average(records,k):
    a=[x[k] for x in records]
    recent=a[-4:]
    return .65*sum(recent)/len(recent)+.35*sum(a)/len(a)


def calculate_factor(e,own,allowed,score,other_score,team_prior,home):
    """Exact StandardScaler + Ridge evaluation from the 2026 replay."""
    try:
        target=e["target"];base=average(own,target);opp=average(allowed,target)
        offset=e["offset"];strength=e["strength"];variant=e["variant"]
        scores=[score-team_prior,score+other_score-45,score-other_score,score-22.5]
        context=[base,(opp-base)/max(base,offset),average(own,"attempts"),average(own,"carries"),int(home)]
        x=scores if variant=="score" else context+scores if variant=="context" else None
        if not x or len(x)!=len(e["coef"]) or len(x)!=len(e["mean"]) or len(x)!=len(e["scale"]):return None
        if not all(number(q) is not None for q in x+e["coef"]+e["mean"]+e["scale"]+[e["intercept"],offset,strength]):return None
        if any(v<=0 for v in e["scale"]) or offset<=0 or not 0<=strength<=1:return None
        residual=e["intercept"]+sum(c*(v-m)/s for c,v,m,s in zip(e["coef"],x,e["mean"],e["scale"]))
        raw=(base+residual*max(base,offset))/max(base,offset*.2)
        lo,hi=(.65,1.35) if target.endswith("_tds") or target=="interceptions" else (.8,1.2)
        return 1+strength*(min(hi,max(lo,raw))-1)
    except (KeyError,TypeError,ValueError,ZeroDivisionError):
        return None


def build_factors(schedule,rows,forecast,locks,season,week,now,weights=None):
    if os.environ.get("FOURTHDOWN_TEAM_SCORE_CONTEXT")=="off":return {}
    weights=weights if weights is not None else load_weights()
    if not weights or weights.get("trained_through_season",season)>=season:return {}
    ftime=stamp(forecast.get("generated_at_utc"))
    if not ftime or ftime>now or now-ftime>timedelta(hours=120) or (forecast.get("season"),forecast.get("week"))!=(season,week):return {}
    by_id={}
    for g in schedule:
        gid=str(g.get("game_id") or "")
        if gid:by_id[gid]=g
    from live.publish_regular_margin import final_ids
    closed=final_ids(locks)
    offense,defense=history(schedule,rows,season,week,now)
    result={}
    for p in forecast.get("games",[]):
        gid=str(p.get("game_id"));g=by_id.get(gid);kick=stamp(p.get("kickoff_utc"))
        if not g or not kick or kick!=game_time(g) or ftime>=kick or now>=kick-timedelta(minutes=15) or gid in closed:continue
        if (p.get("season"),p.get("week"))!=(season,week):continue
        h,a=team(p.get("home")),team(p.get("away"))
        if h!=team(g.get("home_team")) or a!=team(g.get("away_team")):continue
        hp,ap=number(p.get("projected_home_score")),number(p.get("projected_away_score"))
        if hp is None or ap is None or min(hp,ap)<0:continue
        for t,o,score,other,is_home in ((h,a,hp,ap,True),(a,h,ap,hp,False)):
            own,allowed=offense[t],defense[o]
            if min(len(own),len(allowed))<3:continue
            prior=(average(own,"points")*len(own)+3*22.5)/(len(own)+3)
            for metric in ACTIVE:
                e=weights["coefficients"].get(metric,{})
                f=calculate_factor(e,own,allowed,score,other,prior,is_home)
                if f is not None:
                    result[(gid,t,metric)]={"version":VERSION,"factor":f,"team_projected_points":score,
                    "opponent_projected_points":other,"source_forecast_at_utc":ftime.isoformat(),
                    "kickoff_utc":kick.isoformat(),"history_games":len(own),"opponent_history_games":len(allowed)}
    return result


def apply_rows(rows,factors,*,count=False):
    """Current Regular forecasts only; immutable receipts and ML candidates untouched."""
    from live.validate_props import YARD_LIMITS, COUNT_LIMITS
    changed=0;new_adjusted=set()
    for r in rows:
        m=COUNT_MARKETS.get(r.get("market_key")) if count else r.get("stat_key")
        proof=factors.get((str(r.get("game_id")),team(r.get("team")),m))
        if not proof or r.get("team_scoring_context"):continue
        # An approved active ML candidate is authoritative, not a Regular input.
        if (r.get("player_ml_shadow") or {}).get("active") is True:continue
        base=number(r.get("projection"));f=proof["factor"]
        if base is None or base<0:continue
        if m=="anytime_td":
            p=number(r.get("projection_probability"))
            if p is None or not 0<=p<=1:continue
            new=1-(1-min(p,.999999))**f
            r["projection_probability"]=round(new,4)
            r["projection"]=round(100*new,1)
            proof={**proof,"base_probability":p}
        else:
            candidate=round(max(0.,base*f),1)
            cap=YARD_LIMITS.get(m,COUNT_LIMITS.get(m))
            if cap is None or candidate>cap:continue
            r["projection"]=candidate
        r["team_scoring_context"]={**proof,"base_projection":base,"adjusted_projection":r["projection"]}
        changed+=1;new_adjusted.add(id(r))
    # Never introduce a new impossible completions > attempts relationship.
    # If independent count factors conflict, retain both original count values.
    if not count:
        pairs=defaultdict(dict)
        for r in rows:
            if r.get("stat_key") in ("attempts","completions"):
                pairs[(r.get("game_id"),r.get("player_id"),r.get("team"))][r["stat_key"]]=r
        for pair in pairs.values():
            a,c=pair.get("attempts"),pair.get("completions")
            if not a or not c or number(a.get("projection")) is None or number(c.get("projection")) is None:continue
            if c["projection"]<=a["projection"]:continue
            for r in (a,c):
                if id(r) not in new_adjusted:continue
                meta=r.pop("team_scoring_context",None)
                if meta is not None:
                    r["projection"]=meta["base_projection"];changed-=1
    return changed

