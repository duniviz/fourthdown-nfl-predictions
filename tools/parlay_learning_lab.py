"""Research-only joint prop outcome estimates from same-game, completed archives.

This is a game-block analogue estimator, not a drive simulator or a calibrated
sportsbook price. It never writes production files or places a wager.
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from itertools import combinations
import hashlib
import json
import math
from copy import deepcopy
from tools.parlay_scoring_markets import ADDED_MARKETS, paired_team_history, scoring_candidates, retrieve_td_results
from pathlib import Path

MARKETS = {
    "passing_yards": ("player_passing_yards", 40),
    "receiving_yards": ("player_receiving_yards", 20),
    "completions": ("player_passing_completions", 4),
    "receptions": ("player_receptions", 1.5),
}
ROTATION = {"completions": "player_pass_completions", "receptions": "player_receptions"}
MIN_GAMES = 8
MAX_LEGS = 12

def dt(v):
    try:
        x = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return x.astimezone(timezone.utc) if x.tzinfo else None
    except (TypeError, ValueError): return None

def num(v):
    return isinstance(v, (int,float)) and not isinstance(v,bool) and math.isfinite(v)

def read(root, name): return json.loads((root/name).read_text())

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+"\n")

def leg(game_id, player, team, market, regular, ml, line, actual=None):
    if market not in MARKETS or not all(num(x) for x in (regular,ml,line)): return None
    if not player or team not in game_id.split("_")[-2:]: return None
    # Whole lines may push; first version only evaluates half-point lines.
    if abs(line % 1 - .5) > 1e-8: return None
    if (regular-line)*(ml-line)<=0: return None
    side = "over" if regular>line else "under"
    edge = min(abs(regular-line),abs(ml-line))/MARKETS[market][1]
    v=dict(game_id=game_id,player=player,team=team,market=market,side=side,
           regular=regular,ml=ml,line=line,edge=round(min(edge,3),4))
    if num(actual):
        v["actual"]=actual
        v["hit"]=int((actual-line)*(1 if side=="over" else -1)>0)
    return v

def unique(rows, key):
    out=defaultdict(list)
    for x in rows: out[key(x)].append(x)
    return {k:v[0] for k,v in out.items() if len(v)==1}

def historic(root):
    """Use the site's official-lock paired comparison, never reconstructed odds."""
    finals=unique(read(root,"data/game-official-results.json")["rows"],lambda x:x.get("game_id"))
    results=read(root,"data/player-results.json")["rows"]
    teams=defaultdict(set)
    for p in results:
        if p.get("team"): teams[(p.get("game_id"),p.get("player"))].add(p["team"])
    doc=read(root,"data/weekly-card-comparison.json")
    groups=defaultdict(list)
    actuals=defaultdict(set)
    for week in doc["weeks"]:
        for m in week["markets"]:
            if m["market"] not in MARKETS: continue
            for p in m.get("details",[]):
                gid=p.get("game_id"); name=p.get("label"); market=m["market"]
                if gid not in finals or p.get("evidence_source")!="official_lock": continue
                if num(p.get("actual")): actuals[(gid,name,market)].add(p["actual"])
                t=teams.get((gid,name),set())
                if len(t)!=1 or p.get("regular_pick_result") not in ("hit","miss") or p.get("ml_pick_result") not in ("hit","miss"): continue
                r=leg(gid,name,next(iter(t)),market,p.get("regular"),p.get("ml"),p.get("dk_line"),p.get("actual"))
                if not r or "hit" not in r: continue
                expected="hit" if r["hit"] else "miss"
                if p["regular_pick_result"]!=expected or p["ml_pick_result"]!=expected: continue
                groups[gid].append(r)
    out={}
    for gid,ls in groups.items():
        f=finals[gid]; kick=dt(f.get("kickoff_utc"))
        if not kick or not all(num(f.get(k)) for k in ("home_score","away_score")):continue
        clean=unique(ls,lambda x:(x["player"],x["market"]))
        out[gid]={"week":(int(f["season"]),int(f["week"])), "kickoff":kick, "legs":list(clean.values())}
    return out,{k:next(iter(v)) for k,v in actuals.items() if len(v)==1}

def order(ls):
    # Canonical ordering, including ties. Identity is not an explanatory feature.
    return tuple(sorted(ls,key=lambda r:(r["market"],r["side"],r["edge"],r["player"])))

def signature(ls):
    return tuple((r["market"],r["side"]) for r in ls),tuple(ls[i]["team"]==ls[j]["team"] for i,j in ((0,1),(0,2),(1,2)))

def combos(ls):
    best=sorted((r for r in ls if r["market"] not in ADDED_MARKETS),key=lambda r:(-r["edge"],r["player"],r["market"]))[:MAX_LEGS]
    best += [r for r in ls if r["market"] in ADDED_MARKETS]
    return [order(c) for c in combinations(best,3) if len({r["player"] for r in c})==3
            and not {"game_winner","game_spread"}.issubset({r["market"] for r in c})]

class Learner:
    def __init__(self, groups):
        self.legs=defaultdict(lambda:defaultdict(list))
        self.joints=defaultdict(lambda:defaultdict(list))
        self.games=len(groups)
        for gid,g in groups.items():
            for l in g["legs"]:
                self.legs[(l["market"],l["side"])][gid].append(l)
            for c in combos(g["legs"]): self.joints[signature(c)][gid].append(c)

    def marginal(self,l):
        g=self.legs[(l["market"],l["side"])]
        # One aggregate contribution per prior game; avoid treating players in
        # the same contest as independent sample sizes.
        values=[]
        for rows in g.values():
            x=min(rows,key=lambda r:abs(r["edge"]-l["edge"]))
            w=math.exp(-abs(x["edge"]-l["edge"]))
            values.append((w,x["hit"]))
        return (sum(w*y for w,y in values)+3)/(sum(w for w,y in values)+6)

    def estimate(self,c):
        c=order(c)
        probs=[self.marginal(l) for l in c]
        independent=math.prod(probs)
        groups=self.joints[signature(c)]
        if len(groups)<MIN_GAMES: return None
        # A nearest matched combination contributes at most once per game;
        # same market/direction and team relationship, comparable model edges.
        values=[]
        for rows in groups.values():
            dist=lambda r:sum(abs(a["edge"]-b["edge"]) for a,b in zip(c,r))
            x=min(rows,key=dist); w=math.exp(-dist(x)/3)
            values.append((w,sum(l["hit"] << i for i,l in enumerate(x))))
        support=sum(w for w,y in values)
        if support<4: return None
        distribution=[(sum(w for w,y in values if y==state)+12*math.prod(p if state & (1<<i) else 1-p for i,p in enumerate(probs)))/(support+12) for state in range(8)]
        return dict(probability=round(distribution[7],6),independent=round(independent,6),distribution=distribution,
                    training_games=len(values),effective_support=round(support,2),
                    marginal=[round(p,6) for p in probs],legs=list(c))

    def rank(self,legs):
        candidates=[p for c in combos(legs) if (p:=self.estimate(c))]
        return sorted(candidates,key=lambda x:(-x["probability"],-x["training_games"],str([(v["player"],v["market"]) for v in x["legs"]])))

def replay(history):
    """Each held-out week trains only on prior completed weeks."""
    prior={}; rows=[]
    for week in sorted({g["week"] for g in history.values()}):
        model=Learner(prior)
        current={gid:g for gid,g in history.items() if g["week"]==week}
        for gid,g in current.items():
            if not (ranked:=model.rank(g["legs"])):continue
            best=ranked[0]; y=math.prod(l["hit"] for l in best["legs"])
            rows.append(dict(game_id=gid,week=list(week),outcome=y,
                             joint=best["probability"],independent=best["independent"]))
        # All prior week games must have completed before this week's earliest
        # actual kickoff. A conservative 8 hour availability buffer.
        prior.update({gid:g for gid,g in current.items() if g["kickoff"]+timedelta(hours=8)<min((h["kickoff"] for h in history.values() if h["week"]>week),default=datetime.max.replace(tzinfo=timezone.utc))})
    n=len(rows)
    return dict(games=n,hits=sum(x["outcome"] for x in rows),
                joint_brier=round(sum((x["joint"]-x["outcome"])**2 for x in rows)/n,6) if n else None,
                independent_brier=round(sum((x["independent"]-x["outcome"])**2 for x in rows)/n,6) if n else None,
                average_probability=round(sum(x["joint"] for x in rows)/n,6) if n else None,rows=rows)

def live(root,now):
    live=read(root,"data/live-v2.json"); proj=read(root,"data/player-research.json")
    count=read(root,"data/count-projections.json"); rot=read(root,"data/ml-card-rotation.json")
    quotes=read(root,"data/dk-odds.json"); gameodds=read(root,"data/dk-game-odds.json")
    games=unique(live["games"],lambda r:r["game_id"])
    def fresh(v,h=36):
        t=dt(v);return t and timedelta(0)<=now-t<=timedelta(hours=h)
    if quotes.get("bookmaker")!="draftkings" or not fresh(quotes.get("generated_at_utc"),12):return {}
    if proj.get("week")!=live.get("week") or rot.get("week")!=live.get("week"):return {}
    if not fresh(proj.get("generated_at_utc")) or not fresh(rot.get("generated_at_utc")):return {}
    if rot.get("player_generated_at_utc")!=proj.get("generated_at_utc"):return {}
    # Count candidates are valid only if their frozen source hash matches this exact count file.
    count_sha=hashlib.sha256((root/"data/count-projections.json").read_bytes()).hexdigest()
    counts=unique(count["players"],lambda x:(x.get("game_id"),x.get("player_id"),x.get("market_key")))
    players=unique([p for p in proj["players"] if p.get("stat_key") in MARKETS],lambda p:(p.get("game_id"),p.get("player_id"),p.get("stat_key")))
    # Require confirmed active research status, no RB props while workload is unresolved.
    identities=defaultdict(set)
    for p in proj["players"]:
        identities[(p.get("game_id"),p.get("player"))].add(p.get("player_id"))
    select=unique(rot["candidates"],lambda r:(r.get("game_id"),r.get("player_id"),r.get("market")))
    starters=read(root,"data/verified-starters.json")["starters"]
    qb={(r.get("game_id"),r.get("team"),r.get("player")) for r in starters if r.get("position")=="QB" and (r.get("depth_rank")==1 or r.get("status")=="confirmed") and fresh(r.get("observed_at_utc") or r.get("confirmed_at_utc"))}

    odds=unique(gameodds["games"],lambda g:(g.get("home"),g.get("away"),dt(g.get("commence_time"))))
    byquote=defaultdict(list)
    for q in quotes["rows"]:
        if q.get("market_key") not in {v[0] for v in MARKETS.values()}:continue
        observed=dt(q.get("observed_at_utc")); quoted=dt(q.get("last_update"))
        if not (observed and quoted and quoted<=observed<=now and fresh(observed,12) and fresh(quoted,12)):continue
        if not all(num(q.get(k)) for k in ("line","over_price","under_price")):continue
        byquote[(q.get("home_team"),q.get("away_team"),dt(q.get("commence_time")),q.get("player"),q.get("market_key"))].append(q)
    out=defaultdict(list)
    for (gid,pid,market),p in players.items():
        g=games.get(gid);kick=dt(g.get("kickoff_utc")) if g else None
        if not kick or not now<kick<=now+timedelta(days=7):continue
        if p.get("availability_status")!="active" or p.get("position")=="RB" or len(identities[(gid,p.get("player"))])!=1:continue
        # The player record's explicit opponent must agree with the schedule.
        if p.get("team") not in (g["home"],g["away"]):continue
        if market in ("completions","passing_yards") and (gid,p.get("team"),p.get("player")) not in qb:continue
        og=odds.get((g["home"],g["away"],kick))
        if not og or og.get("bookmaker")!="draftkings":continue
        mlrow=select.get((gid,pid,ROTATION.get(market,market)))
        if not mlrow or dt(mlrow.get("kickoff_utc"))!=kick or not fresh(mlrow.get("generated_at_utc")):continue
        if market in ROTATION:
            cp=counts.get((gid,pid,ROTATION[market]))
            if not cp or mlrow.get("count_source_sha256")!=count_sha or mlrow.get("source_forecast_at_utc")!=count.get("generated_at_utc"):continue
            regular=cp.get("projection")
        else: regular=p.get("projection")
        ml=mlrow.get("predictions",{}).get((mlrow.get("selected") or {}).get("model"))
        qlist=byquote.get((og["home_team"],og["away_team"],kick,p["player"],MARKETS[market][0]),[])
        if not qlist:continue
        # Use latest actual provider observation, and reject ambiguous quotes.
        latest=max(dt(q["observed_at_utc"]) for q in qlist)
        qset=[q for q in qlist if dt(q["observed_at_utc"])==latest]
        if len({(q["line"],q["over_price"],q["under_price"]) for q in qset})!=1:continue
        q=max(qset,key=lambda x:dt(x["last_update"]))
        l=leg(gid,p["player"],p["team"],market,regular,ml,q["line"])
        if not l:continue
        l.update(player_id=pid,quote_observed_at=q["observed_at_utc"],quote_updated_at=q["last_update"],price=q[l["side"]+"_price"])
        out[gid].append(l)
    return {gid:dict(kickoff=g["kickoff_utc"],home=g["home"],away=g["away"],legs=out.get(gid,[])) for gid,g in games.items() if dt(g.get("kickoff_utc")) and now<dt(g["kickoff_utc"])<=now+timedelta(days=7)}

def grade_frozen(records, final_rows, player_rows, now):
    """Settle the frozen research picks, independent of the official pick report.

    Official-lock eligibility is a forecast property, not a condition for using
    verified actual statistics to settle a separate, pregame Lab receipt.
    Never re-grade against a newer line or resolve by display name.
    """
    finals=defaultdict(list)
    players=defaultdict(list)
    record_counts=defaultdict(int)
    for f in final_rows:
        finals[f.get("game_id")].append(f)
    for p in player_rows:
        if p.get("player_id"):
            players[(p.get("game_id"),p["player_id"],p.get("team"),p.get("stat_key"))].append(p)
    for r in records:
        record_counts[r.get("game_id")]+=1

    grades=[]; settlements=[]
    for r in records:
        gid=r.get("game_id")
        settlement=dict(game_id=gid,status="pending",legs=[])
        settlements.append(settlement)
        def stop(status, reason):
            settlement.update(status=status,reason=reason)

        kick=dt(r.get("kickoff")); captured=dt(r.get("captured_at"))
        top=r.get("top") or {}
        legs=top.get("legs")
        probability=top.get("probability")
        teams=gid.split("_")[-2:] if isinstance(gid,str) and len(gid.split("_"))==4 else []
        if record_counts[gid]!=1:
            stop("ambiguous","multiple frozen receipts for game");continue
        if not (kick and captured and captured<kick and len(teams)==2 and teams[0]!=teams[1]
                and isinstance(legs,list) and len(legs)==3
                and num(probability) and 0<=probability<=1):
            stop("invalid","invalid frozen receipt");continue
        if any(not isinstance(l,dict) or l.get("game_id")!=gid or not l.get("player_id")
               or l.get("team") not in teams or l.get("market") not in MARKETS
               or l.get("side") not in ("over","under") or not num(l.get("line"))
               for l in legs) or len({l["player_id"] for l in legs})!=3:
            stop("invalid","invalid or duplicated frozen leg identity");continue
        if now<=kick+timedelta(hours=8):
            stop("pending","awaiting eight-hour final-stat delay");continue
        fs=finals.get(gid,[])
        if not fs:
            stop("pending","verified final not yet available");continue
        if len(fs)!=1:
            stop("ambiguous","multiple final game rows");continue
        f=fs[0]
        if dt(f.get("kickoff_utc"))!=kick or (f.get("away"),f.get("home"))!=tuple(teams):
            stop("ambiguous","final game identity does not match frozen game");continue
        if not all(num(f.get(k)) for k in ("home_score","away_score")):
            stop("pending","verified final score not yet available");continue

        for l in legs:
            key=(gid,l["player_id"],l["team"],l["market"])
            candidates=players.get(key,[])
            item={k:l[k] for k in ("player_id","team","market","side","line")}
            settlement["legs"].append(item)
            if len(candidates)>1:
                item.update(status="ambiguous",reason="multiple exact player-stat rows");continue
            if not candidates:
                item.update(status="missing",reason="no exact final player-stat row");continue
            row=candidates[0]
            # An explicitly void source statistic is separate from a missing
            # row. A missing value is not evidence of inactivity or zero yards.
            if row.get("actual_status")=="void":
                item.update(status="void",reason="source marks actual void");continue
            value=row.get("actual")
            if not num(value):
                item.update(status="missing",reason="no numeric final actual");continue
            item.update(actual=value,status=("push" if value==l["line"] else
                    "hit" if (value>l["line"])==(l["side"]=="over") else "miss"))
        statuses={l["status"] for l in settlement["legs"]}
        if statuses<= {"hit","miss"}:
            outcome=int(statuses=={"hit"})
            settlement.update(status="hit" if outcome else "miss")
            grades.append(dict(game_id=gid,outcome=outcome,probability=probability))
        else:
            for status in ("ambiguous","missing","void","push"):
                if status in statuses:
                    stop(status,"one or more legs not eligible for a binary three-leg grade");break
    return grades,settlements

def run(root,now,collect_td=False):
    history,actuals=historic(root)
    training={gid:g for gid,g in history.items() if g["kickoff"]+timedelta(hours=8)<now}
    model=Learner(training)
    report=read(root,"lab/data/parlay-learning-snapshots.json") if (root/"lab/data/parlay-learning-snapshots.json").exists() else {"records":[]}
    records=report["records"]
    frozen={r["game_id"] for r in records}
    upcoming=[]
    live_games=live(root,now)
    for gid,g in live_games.items():
        ranked=model.rank(g["legs"])
        upcoming.append(dict(game_id=gid,kickoff=g["kickoff"],home=g["home"],away=g["away"],eligible_legs=len(g["legs"]),top=ranked[0] if ranked else None))
        if ranked and gid not in frozen and timedelta(0)<dt(g["kickoff"])-now<=timedelta(hours=24):
            records.append(dict(game_id=gid,kickoff=g["kickoff"],captured_at=now.isoformat(),top=ranked[0]))
    final_file=root/"data/game-official-results.json"
    player_file=root/"data/player-results.json"
    grades,settlements=grade_frozen(records,
        read(root,"data/game-official-results.json")["rows"] if final_file.exists() else [],
        read(root,"data/player-results.json")["rows"] if player_file.exists() else [],now)
    n=len(grades)
    out=dict(schema_version=1,research_only=True,production_changed=False,generated_at_utc=now.isoformat(),
             method="same-game historical outcome analogues, shrunk toward learned independent rates",
             training_games=len(training),replay=replay(training),upcoming=upcoming,
             prospective=dict(frozen=len(records),graded=n,hits=sum(g["outcome"] for g in grades),
                              brier=round(sum((g["probability"]-g["outcome"])**2 for g in grades)/n,6) if n else None,
                              grades=grades,settlements=settlements))
    if (root/"data/game-official-results.json").exists():
        expanded_history=deepcopy(training)
        expanded_actuals=dict(actuals)
        paired_team_history(root,expanded_history,expanded_actuals)
        expanded_records=report.get("expanded_records",[])
        final_games=unique(read(root,"data/game-official-results.json")["rows"],lambda x:x.get("game_id"))
        player_final=defaultdict(set)
        for row in read(root,"data/player-results.json")["rows"]:
            if row.get("player_id") and num(row.get("actual")):
                player_final[(row.get("game_id"),row["player_id"],row.get("stat_key"))].add(row["actual"])
        if collect_td: retrieve_td_results(root,[r for r in expanded_records
            if (k:=dt(r.get("kickoff"))) and k+timedelta(hours=8)<now])
        # Only actual outcomes of earlier, prospectively captured candidates
        # may extend the training set. Never infer a missing touchdown as zero.
        expanded_grades=[]
        for r in expanded_records:
            gid=r["game_id"]; kick=dt(r.get("kickoff")); frozen_at=dt(r.get("captured_at"))
            if not kick or not frozen_at or not frozen_at<kick or kick+timedelta(hours=8)>=now:continue
            f=final_games.get(gid)
            if not f or dt(f.get("kickoff_utc"))!=kick or f.get("home")!=r.get("home") or f.get("away")!=r.get("away") or not all(num(f.get(k)) for k in ("home_score","away_score")):continue
            rows=[]
            for l in r["legs"]:
                market=l["market"]; value=(r.get("td_results") or {}).get("actuals",{}).get(l.get("player_id")) if market=="anytime_td" else expanded_actuals.get((gid,l["player"],market))
                if market not in ADDED_MARKETS:
                    # Match exact stable ID where available; do not substitute
                    # another player with the same display name.
                    vals=player_final.get((gid,l.get("player_id"),market),set())
                    value=next(iter(vals)) if len(vals)==1 else None
                if not num(value) or value==l["line"]:continue
                rows.append(dict(l,actual=value,hit=int((value>l["line"])==(l["side"]=="over"))))
            if rows:
                g=expanded_history.setdefault(gid,dict(week=(int(gid.split("_")[0]),int(gid.split("_")[1])),kickoff=kick,legs=[]))
                # Prefer the prospectively frozen observations if the same
                # player/market also appears in the official archive.
                replaced={(l["player"],l["market"]) for l in rows}
                g["legs"]=[l for l in g["legs"] if (l["player"],l["market"]) not in replaced]+rows
            top=r.get("top")
            if top:
                hit_by={(l["player"],l["market"],l["line"],l["side"]):l["hit"] for l in rows}
                values=[hit_by.get((l["player"],l["market"],l["line"],l["side"])) for l in top["legs"]]
                if all(v is not None for v in values):
                    expanded_grades.append(dict(game_id=gid,outcome=math.prod(values),probability=top["probability"]))
        expanded_model=Learner(expanded_history)
        candidates=scoring_candidates(root,now,deepcopy(live_games))
        seen={r["game_id"] for r in expanded_records}
        expanded=[]
        for gid,g in candidates.items():
            ranked=expanded_model.rank(g["legs"])
            top=ranked[0] if ranked else None
            added=[l for l in g["legs"] if l["market"] in ADDED_MARKETS]
            expanded.append(dict(game_id=gid,kickoff=g["kickoff"],home=g["home"],away=g["away"],
                eligible_legs=len(g["legs"]),scoring_candidates=added,top=top))
            if added and gid not in seen and timedelta(0)<dt(g["kickoff"])-now<=timedelta(hours=24):
                expanded_records.append(dict(game_id=gid,kickoff=g["kickoff"],home=g["home"],away=g["away"],
                    captured_at=now.isoformat(),legs=g["legs"],top=top))
        report["expanded_records"]=expanded_records
        n=len(expanded_grades)
        out["expanded"]=dict(training_games=len(expanded_history),replay=replay(expanded_history),upcoming=expanded,
            scoring_training={m:sum(any(l["market"]==m for l in g["legs"]) for g in expanded_history.values()) for m in sorted(ADDED_MARKETS)},
            prospective=dict(frozen=len(expanded_records),ranked=sum(bool(r.get("top")) for r in expanded_records),graded=n,
                hits=sum(g["outcome"] for g in expanded_grades),
                brier=round(sum((g["probability"]-g["outcome"])**2 for g in expanded_grades)/n,6) if n else None,
                grades=expanded_grades))
    write(root/"lab/data/parlay-learning.json",out)
    write(root/"lab/data/parlay-learning-snapshots.json",{"schema_version":1,"records":records,**({"expanded_records":report["expanded_records"]} if "expanded_records" in report else {})})
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,default=Path("."));p.add_argument("--collect-td-finals",action="store_true");args=p.parse_args()
    result=run(args.root,datetime.now(timezone.utc),args.collect_td_finals)
    print(json.dumps({k:result[k] for k in ("training_games","prospective")}|{"replay":{k:v for k,v in result["replay"].items() if k!="rows"},"upcoming_games":len(result["upcoming"])},indent=2))
