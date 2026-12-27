"""Additional research-only scoring legs; frozen source quotes are never rewritten."""
from datetime import timedelta
from collections import defaultdict
import math
import json
import urllib.request

TEAM_MARKETS = {"game_winner", "game_spread", "game_total"}
ADDED_MARKETS = TEAM_MARKETS | {"anytime_td"}

def scoring_leg(gid, market, home, away, regular, ml, line, actual=None):
    from tools.parlay_learning_lab import num
    if not all(num(v) for v in (regular, ml, line)) or (regular-line)*(ml-line)<=0:
        return None
    if market != "game_winner" and abs(line % 1 - .5)>1e-8:
        return None
    side = "over" if regular>line else "under"
    team = "GAME" if market=="game_total" else (home if side=="over" else away)
    scale = 10 if market=="game_total" else 7
    v=dict(game_id=gid,player="GAME:"+market,team=team,market=market,side=side,
           regular=regular,ml=ml,line=line,edge=round(min(min(abs(regular-line),abs(ml-line))/scale,3),4))
    if num(actual) and actual!=line:
        v.update(actual=actual,hit=int((actual>line)==(side=="over")))
    return v

def paired_team_history(root, history, actuals):
    from tools.parlay_learning_lab import read, unique, dt, num
    finals=unique(read(root,"data/game-official-results.json")["rows"],lambda x:x["game_id"])
    locks=unique(read(root,"data/game-official-pregame-locks.json")["records"],lambda x:x["game_id"])
    for w in read(root,"data/weekly-card-comparison.json")["weeks"]:
        for group in w["markets"]:
            if group["market"] not in ("game_margin_home","game_total"):continue
            for p in group.get("details",[]):
                gid=p["game_id"]; f=finals.get(gid); lock=locks.get(gid)
                if not f or not lock or gid not in history or p.get("evidence_source")!="official_lock":continue
                if f.get("lock_status")!="official" or not all(num(f.get(k)) for k in ("home_score","away_score")):continue
                kick=dt(f.get("kickoff_utc")); capture=dt(lock.get("captured_at_utc"))
                if not kick or not capture or not capture<kick or dt(lock.get("kickoff_utc"))!=kick:continue
                home,away=f["home"],f["away"]; actual=f["home_score"]-f["away_score"]
                m=group["market"]
                if m=="game_margin_home":
                    # A winner requires a frozen prediction and completed non-tie;
                    # old locks do not preserve moneyline prices. No ROI backtest.
                    legs=[scoring_leg(gid,"game_winner",home,away,p["regular"],p["ml"],0,actual)]
                    if num(p.get("dk_line")):legs.append(scoring_leg(gid,"game_spread",home,away,p["regular"],p["ml"],-p["dk_line"],actual))
                else:
                    actual=f["home_score"]+f["away_score"]
                    legs=[scoring_leg(gid,"game_total",home,away,p["regular"],p["ml"],p["dk_line"],actual)]
                for l in legs:
                    if not l or "hit" not in l:continue
                    if l["market"]!="game_winner" and any(p.get(k)!=("hit" if l["hit"] else "miss") for k in ("regular_pick_result","ml_pick_result")):continue
                    history[gid]["legs"].append(l)
                    actuals[(gid,l["player"],l["market"])]=actual
    # Actual final score is usable to grade any earlier frozen line even if the
    # final official line differed, provided the exact game is final.
    for gid,f in finals.items():
        if f.get("lock_status")=="official" and all(num(f.get(k)) for k in ("home_score","away_score")):
            for m,x in (("game_winner",f["home_score"]-f["away_score"]),("game_spread",f["home_score"]-f["away_score"]),("game_total",f["home_score"]+f["away_score"])):
                actuals[(gid,"GAME:"+m,m)]=x

def price(v):
    try:
        x=float(v)
        return x if math.isfinite(x) and abs(x)>=100 else None
    except (TypeError,ValueError):return None

def scoring_candidates(root, now, upcoming):
    from tools.parlay_learning_lab import read, unique, dt, num
    gdoc=read(root,"data/live-v2.json"); r=read(root,"data/ml-card-rotation.json")
    pdoc=read(root,"data/player-research.json"); qdoc=read(root,"data/dk-odds.json")
    games=unique(gdoc["games"],lambda x:x["game_id"])
    rotation=unique(r["candidates"],lambda x:(x["game_id"],x["player_id"],x["market"]))
    odds=unique(read(root,"data/dk-game-odds.json")["games"],lambda x:(x.get("home"),x.get("away"),dt(x.get("commence_time"))))
    def fresh(t,h=12):
        d=dt(t);return d and timedelta(0)<=now-d<=timedelta(hours=h)
    def quote(og,fields):
        pairs=[(dt(og.get(f+"_last_verified_at_utc")),dt(og.get(f+"_observed_at_utc"))) for f in fields]
        if not pairs or not all(a and b and a<=b<=now and fresh(a) and fresh(b) for a,b in pairs):return None
        return min(a for a,b in pairs).isoformat(),max(b for a,b in pairs).isoformat()
    def selected(gid,market,kick):
        x=rotation.get((gid,"GAME",market))
        if not x or dt(x.get("kickoff_utc"))!=kick or not fresh(x.get("generated_at_utc"),36) or x.get("source_forecast_at_utc")!=gdoc.get("generated_at_utc"):return None
        return x.get("predictions",{}).get((x.get("selected") or {}).get("model"))
    tdquotes=defaultdict(list)
    if qdoc.get("bookmaker")=="draftkings" and fresh(qdoc.get("generated_at_utc")):
        for q in qdoc["rows"]:
            if q.get("market_key")!="player_anytime_td" or q.get("line")!=.5:continue
            a,b=dt(q.get("last_update")),dt(q.get("observed_at_utc"))
            v=price(q.get("yes_price") if q.get("yes_price") is not None else q.get("over_price"))
            if a and b and a<=b<=now and fresh(a) and fresh(b) and v is not None:
                tdquotes[(q.get("home_team"),q.get("away_team"),dt(q.get("commence_time")),q.get("player"))].append((b,a,v))
    ps=unique([x for x in pdoc["players"] if x.get("stat_key")=="anytime_td"],lambda x:(x.get("game_id"),x.get("player")))
    simdoc=read(root,"data/simulations.json")
    simulations=unique(simdoc["players"],lambda x:(x.get("game_id"),x.get("player_id"),x.get("stat_key"))) if simdoc.get("forecast_generated_at_utc")==gdoc.get("generated_at_utc") else {}
    for gid,u in upcoming.items():
        g=games.get(gid);kick=dt(u["kickoff"]);home,away=u["home"],u["away"]
        og=odds.get((home,away,kick))
        if not g or not kick or not now<kick or not og or og.get("bookmaker")!="draftkings" or not fresh(gdoc.get("generated_at_utc"),36):continue
        margin=g.get("projected_margin_home");total=g.get("projected_total")
        mlmargin=selected(gid,"game_margin_home",kick);mltotal=selected(gid,"game_total",kick)
        for m,reg,ml,line,field,prices in (
            ("game_winner",margin,mlmargin,0,None,("home_moneyline_price","away_moneyline_price")),
            ("game_spread",margin,mlmargin,-og["home_spread"] if num(og.get("home_spread")) else None,"home_spread",("home_spread_price","away_spread_price")),
            ("game_total",total,mltotal,og.get("total"),"total",("over_price","under_price"))):
            l=scoring_leg(gid,m,home,away,reg,ml,line)
            if not l:continue
            stamps=quote(og,([field] if field else [])+list(prices))
            v=price(og.get(prices[0 if l["side"]=="over" else 1]))
            if stamps and v is not None:
                l.update(quote_updated_at=stamps[0],quote_observed_at=stamps[1],price=v,forecast_at=gdoc["generated_at_utc"])
                u["legs"].append(l)
        if pdoc.get("week")!=gdoc.get("week") or pdoc.get("season")!=gdoc.get("season") or not fresh(pdoc.get("generated_at_utc"),36):continue
        # A point average can lean over while a skewed simulation's median
        # leans under. For the expanded trial only, exclude a player leg when
        # a matching simulation directly contradicts its mean-based side.
        clean=[]
        for l in u["legs"]:
            sim=simulations.get((gid,l.get("player_id"),l["market"]))
            if sim:
                pairs=((sim.get("mean_projection"),sim.get("median"),l.get("regular")),
                       (sim.get("ml_candidate_projection"),sim.get("ml_median"),l.get("ml")))
                if any(all(num(x) for x in (center,median,forecast)) and abs(center-forecast)<.051
                    and (median-l["line"])*(forecast-l["line"])<0 for center,median,forecast in pairs):continue
            clean.append(l)
        u["legs"]=clean
        candidates=[]
        for (pgid,name),p in ps.items():
            prob=p.get("projection_probability")
            if pgid!=gid or p.get("availability_status")!="active" or not p.get("player_id") or not p.get("espn_athlete_id") or p.get("team") not in (home,away) or p.get("opponent")!=(away if p.get("team")==home else home) or not num(prob) or not 0<prob<1:continue
            qs=tdquotes.get((og["home_team"],og["away_team"],kick,name),[])
            if not qs:continue
            latest=max(q[0] for q in qs);matches=[q for q in qs if q[0]==latest]
            if len({q[2] for q in matches})!=1:continue
            obs,quoted,v=max(matches)
            implied=100/(100+v) if v>0 else -v/(100-v)
            # Model probability is a single regular forecast, not an ML output.
            candidates.append(dict(game_id=gid,player=name,player_id=p["player_id"],espn_athlete_id=str(p["espn_athlete_id"]),
                team=p["team"],market="anytime_td",side="over",line=.5,regular=prob,ml=None,edge=round(prob,4),
                probability_model=prob,market_implied_probability=implied,price=v,forecast_at=pdoc["generated_at_utc"],
                quote_updated_at=quoted.isoformat(),quote_observed_at=obs.isoformat()))
        # Capture the three highest model probabilities as development candidates; no fabricated ML agreement.
        u["legs"].extend(sorted(candidates,key=lambda x:(-x["probability_model"],x["player_id"]))[:3])
    return upcoming

def td_box_results(detail,game,legs):
    """Require exact final identity, complete scorer attribution, and participant evidence."""
    from tools.parlay_learning_lab import dt
    comp=(detail.get("header",{}).get("competitions") or [{}])[0]
    teams={x.get("homeAway"):x.get("team",{}).get("abbreviation") for x in comp.get("competitors",[])}
    # ESPN uses LAR whereas this repository uses LA.
    teams={k:("LA" if v=="LAR" else v) for k,v in teams.items()}
    if teams!={"home":game["home"],"away":game["away"]} or dt(comp.get("date"))!=dt(game["kickoff"]) or not comp.get("status",{}).get("type",{}).get("completed"):return {}
    names=defaultdict(set);participants=set()
    for t in detail.get("boxscore",{}).get("players",[]):
        team=t.get("team",{}).get("abbreviation");team="LA" if team=="LAR" else team
        for cat in t.get("statistics",[]):
            for a in cat.get("athletes",[]):
                athlete=a.get("athlete",{});pid=str(athlete.get("id") or "");name=athlete.get("displayName")
                if pid and name and a.get("stats"):
                    participants.add((team,pid));names[team].add((name,pid))
    # All touchdowns must be credited unambiguously. If a scorer is not
    # captured in the full box, do not turn other players into false misses.
    scoring=detail.get("scoringPlays")
    if not isinstance(scoring,list) or not scoring:return {}
    scored=set()
    previous=(0,0)
    for s in scoring:
        points=(s.get("homeScore"),s.get("awayScore"))
        if not all(isinstance(v,int) for v in points):return {}
        delta=tuple(x-y for x,y in zip(points,previous));previous=points
        # A complete scoring log may record a TD with its try in the same
        # entry. Missing plays or unrecognized score jumps stay ungraded.
        is_td=s.get("scoringType",{}).get("abbreviation")=="TD"
        if min(delta)<0 or (delta[0] and delta[1]) or not (6<=sum(delta)<=8 if is_td else 0<sum(delta)<=3):return {}
        if not is_td:continue
        team=s.get("team",{}).get("abbreviation");team="LA" if team=="LAR" else team
        possible={pid for name,pid in names[team] if (s.get("text") or "").startswith(name+" ")}
        if len(possible)!=1:return {}
        scored.add((team,next(iter(possible))))
    # Verify score progression ends at final score to avoid incomplete scoring feed.
    try:
        final={x["homeAway"]:int(x["score"]) for x in comp["competitors"]}
        if scoring[-1].get("homeScore")!=final["home"] or scoring[-1].get("awayScore")!=final["away"]:return {}
    except (KeyError,TypeError,ValueError):return {}
    return {l["player_id"]:int((l["team"],l["espn_athlete_id"]) in scored) for l in legs if (l["team"],l["espn_athlete_id"]) in participants}

def retrieve_td_results(root,records):
    from tools.parlay_learning_lab import read
    events=defaultdict(set)
    for x in read(root,"data/player-final-stats.json")["rows"]:
        if x.get("event_id"):events[x["game_id"]].add(str(x["event_id"]))
    for r in records:
        tdlegs=[l for l in r["legs"] if l["market"]=="anytime_td"]
        if not tdlegs or "td_results" in r or len(events[r["game_id"]])!=1:continue
        eid=next(iter(events[r["game_id"]]))
        if not eid.isdigit():continue
        try:
            with urllib.request.urlopen("https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event="+eid,timeout=15) as f:detail=json.load(f)
            values=td_box_results(detail,r,tdlegs)
        except (OSError,ValueError):continue
        if values:r["td_results"]={"event_id":eid,"actuals":values}
