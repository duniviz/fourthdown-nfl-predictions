#!/usr/bin/env python3
"""Publish descriptive, prior-week-only NFL matchup context; no model or odds writes."""
import argparse
import csv
import io
import json
import math
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

BASE = "https://github.com/nflverse/nflverse-data/releases/download"
SCHEDULE = BASE + "/schedules/games.csv"
ALIASES = {"JAC":"JAX","LA":"LAR","STL":"LAR","SD":"LAC","OAK":"LV","WSH":"WAS"}
MARKETS = {"passing_yards":("attempts","passing_yards"),"player_pass_completions":("attempts","completions"),
           "player_pass_attempts":("attempts","attempts"),"rushing_yards":("carries","rushing_yards"),
           "player_rush_attempts":("carries","carries"),"receiving_yards":("targets","receiving_yards"),
           "player_receptions":("targets","receptions")}
POS = {"QB":("passing_yards","player_pass_completions","player_pass_attempts","rushing_yards","player_rush_attempts"),
       "RB":("rushing_yards","player_rush_attempts","receiving_yards","player_receptions"),
       "WR":("receiving_yards","player_receptions"),"TE":("receiving_yards","player_receptions"),
       "FB":("rushing_yards","player_rush_attempts","receiving_yards","player_receptions")}
MIN_VOLUME = {"attempts":8,"carries":2,"targets":1.5}

def team(s):
    return ALIASES.get(str(s or "").upper(),str(s or "").upper())

def number(s):
    try:
        v=float(s)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None

def read_csv(url,path=None):
    if path:
        with open(path,encoding="utf-8-sig",newline="") as f:
            return list(csv.DictReader(f))
    req=urllib.request.Request(url,headers={"User-Agent":"FourthDown-similar-matchups/1.0"})
    with urllib.request.urlopen(req,timeout=90) as f:
        return list(csv.DictReader(io.StringIO(f.read().decode("utf-8-sig"))))

def kickoff(g):
    try:
        return datetime.fromisoformat(g["gameday"]+"T"+g["gametime"]).replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
    except (ValueError, KeyError, TypeError):
        return None

def distance(a,b,scales):
    if a is None or b is None or len(a)!=len(scales) or len(b)!=len(scales): return math.inf
    return math.sqrt(mean(((x-y)/s)**2 for x,y,s in zip(a,b,scales)))

def game_metrics(row):
    keys=("passing_epa","rushing_epa","attempts","sacks_suffered","carries")
    vals=[number(row.get(k)) for k in keys]
    if any(v is None for v in vals): return None
    p,r,a,s,c=vals
    if min(a,s,c)<0 or a+s<=0 or c<=0: return None
    return p,r,a+s,c,s

def build(schedule,team_rows,player_rows,season,now):
    # Keep only exact game/team pairs with valid schedule dates and completed scores.
    games={}
    for g in schedule:
        if str(g.get("season"))!=str(season) or g.get("game_type") not in ("REG","WC","DIV","CON","SB"): continue
        t=kickoff(g)
        if not t: continue
        h,a=team(g["home_team"]),team(g["away_team"])
        if not h or not a or h==a: continue
        hs,aws=number(g.get("home_score")),number(g.get("away_score"))
        games[g["game_id"]]={"id":g["game_id"],"week":int(g["week"]),"kick":t,"home":h,"away":a,
                            "hs":hs,"as":aws,"final":hs is not None and aws is not None and t<now}
    def valid(r):
        g=games.get(r.get("game_id"))
        if not g or not g["final"] or str(r.get("season"))!=str(season) or r.get("season_type") not in ("REG","POST"):return None
        if int(r["week"])!=g["week"]:return None
        t,o=team(r.get("team")),team(r.get("opponent_team"))
        if (t,o) not in ((g["home"],g["away"]),(g["away"],g["home"])):return None
        return g,t,o
    trows={}
    duplicate=set()
    for r in team_rows:
        x=valid(r)
        if not x:continue
        g,t,o=x; k=(g["id"],t)
        if k in trows: duplicate.add(k)
        trows[k]=game_metrics(r)
    for k in duplicate:trows.pop(k,None)
    # Both sides need valid metrics; fail closed rather than treat missing plays as zero.
    history=defaultdict(list); phist=defaultdict(list); defensive=defaultdict(list); players_by_week=defaultdict(list)
    prows={}; duplicates=set()
    for r in player_rows:
        x=valid(r)
        pos=r.get("position"); pid=r.get("player_id")
        if not x or pos not in POS or not pid:continue
        g,t,o=x; k=(g["id"],t,pid)
        if k in prows:duplicates.add(k)
        prows[k]=(g,t,o,pos,r)
    for k in duplicates:prows.pop(k,None)
    # Positional averages exclude games without any recorded row for that position.
    pos_allowed=defaultdict(dict)
    game_players=defaultdict(list)
    for g,t,o,pos,r in prows.values():
        vals={m:number(r.get(col)) for m,(vol,col) in MARKETS.items()}
        vols={v:number(r.get(v)) for v in MIN_VOLUME}
        if any(v is None for v in vols.values()):continue
        player={"id":r["player_id"],"name":r.get("player_display_name") or r.get("player_name") or "",
                "pos":pos,"team":t,"opp":o,"week":g["week"],"game":g["id"],"kick":g["kick"],"vals":vals,"vols":vols}
        game_players[g["id"]].append(player)
        for market in POS[pos]:
            if not market.endswith("_yards") or vals[market] is None:continue
            k=(g["id"],o,pos,market)
            pos_allowed[k][player["id"]]=vals[market]
    # Each week's profiles are frozen from strictly earlier completed weeks.
    team_prof={}; def_prof={}; role_prof={}; prior_players=defaultdict(list); completed_team={}
    for week in sorted({g["week"] for g in games.values()}):
        for t,h in history.items():
            if len(h)<3:continue
            recent=h[-6:]
            def rates(unit):
                a=[r[unit] for r in recent]
                return sum(x[0] for x in a)/sum(x[2] for x in a),sum(x[1] for x in a)/sum(x[3] for x in a)
            off=rates("off"); de=rates("def")
            pace=mean(r["off"][2]+r["off"][3] for r in recent)
            team_prof[(week,t)]=(*off,*de,pace)
        for (d,pos,m),h in defensive.items():
            if len(h)>=3 and (week,d) in team_prof:
                a=team_prof[(week,d)]; v=mean(h[-6:])
                def_prof[(week,d,pos,m)]=(a[2] if m!="rushing_yards" else a[3],v)
        for pid,h in prior_players.items():
            if len(h)<3:continue
            last=h[-1]
            if week-last["week"]>3:continue
            # Workload only, from prior recorded appearances; no target-game touches.
            same=[r for r in h[-5:] if r["pos"]==last["pos"] and r["team"]==last["team"]]
            if len(same)<3:continue
            for m in POS[last["pos"]]:
                v,col=MARKETS[m];volume=mean(r["vols"][v] for r in same)
                if volume<MIN_VOLUME[v]:continue
                ys=[r["vals"][m] for r in same if r["vals"][m] is not None]
                if len(ys)<3:continue
                role_prof[(week,pid,m)]={"volume":volume,"avg":mean(ys),"team":last["team"],"pos":last["pos"],"name":last["name"]}
        for g in sorted((g for g in games.values() if g["week"]==week and g["final"]),key=lambda g:g["kick"]):
            h,a=g["home"],g["away"]
            metrics={t:trows.get((g["id"],t)) for t in (h,a)}
            if any(x is None for x in metrics.values()):continue
            completed_team[g["id"]]=g
            for t,o,pf,pa in ((h,a,g["hs"],g["as"]),(a,h,g["as"],g["hs"])):
                history[t].append({"g":g,"opp":o,"pf":pf,"pa":pa,"off":metrics[t],"def":metrics[o]})
                for pos,ms in POS.items():
                    for m in ms:
                        if not m.endswith("_yards"):continue
                        values=pos_allowed.get((g["id"],t,pos,m))
                        if values: defensive[(t,pos,m)].append(sum(values.values()))
            for r in game_players[g["id"]]:
                prior_players[r["id"]].append(r); players_by_week[week].append(r)
    # Retain this active slate and next slate. Each target uses earlier weeks only.
    upcoming=[g for g in games.values() if g["kick"]>=now and not g["final"]]
    if not upcoming: return {}
    first=min(g["week"] for g in upcoming)
    targets=[g for g in games.values() if first<=g["week"]<=first+1]
    result={}
    def sample(rows):
        return {"games":len(rows),"average":round(mean(r["value"] for r in rows),1),"examples":rows} if len(rows)>=3 else None
    for g in targets:
        w=g["week"]; teams={}
        for t,o in ((g["home"],g["away"]),(g["away"],g["home"])):
            target=team_prof.get((w,o)); matches=[]
            for r in [r for r in history[t] if r["g"]["week"]<w][-10:]:
                other=team_prof.get((r["g"]["week"],r["opp"]))
                d=distance(target,other,(.22,.22,.22,.22,9))
                if d<=1.0:matches.append((d,r))
            rows=[r for _,r in sorted(matches,key=lambda x:(x[0],-x[1]["g"]["week"]))[:5]]
            if len(rows)>=3:
                teams[t]={"games":len(rows),"wins":sum(r["pf"]>r["pa"] for r in rows),"losses":sum(r["pf"]<r["pa"] for r in rows),
                          "ties":sum(r["pf"]==r["pa"] for r in rows),"pf":round(mean(r["pf"] for r in rows),1),"pa":round(mean(r["pa"] for r in rows),1),
                          "examples":[{"week":r["g"]["week"],"opponent":r["opp"],"pf":r["pf"],"pa":r["pa"]} for r in rows]}
        players={}
        for (rw,pid,m),role in role_prof.items():
            if rw!=w or role["team"] not in (g["home"],g["away"]):continue
            t=role["team"]; o=g["away"] if t==g["home"] else g["home"]; pos=role["pos"]
            volkey,_=MARKETS[m]; defense_market={"attempts":"passing_yards","carries":"rushing_yards","targets":"receiving_yards"}[volkey]
            target=def_prof.get((w,o,pos,defense_market)); comparable=[]
            scale=60 if pos=="QB" and defense_market=="passing_yards" else 35
            for r in [r for r in prior_players[pid] if r["week"]<w and r["team"]==t and r["pos"]==pos][-10:]:
                old=def_prof.get((r["week"],r["opp"],pos,defense_market))
                d=distance(target,old,(.22,scale))
                if d<=1.0 and r["vals"][m] is not None:comparable.append((d,r))
            own=sample([{"week":r["week"],"opponent":r["opp"],"value":r["vals"][m]} for _,r in sorted(comparable,key=lambda x:(x[0],-x[1]["week"]))[:5]])
            peers=[]
            for r in [r for ww in range(max(1,w-10),w) for r in players_by_week[ww] if r["opp"]==o and r["id"]!=pid and r["pos"]==pos]:
                other=role_prof.get((r["week"],r["id"],m))
                if not other or r["vals"][m] is None:continue
                ratio=other["volume"]/role["volume"]
                if not .65<=ratio<=1.35:continue
                d=abs(math.log(ratio))
                peers.append((d,r))
            examples=[]; ids=set(); gids=set()
            for _,r in sorted(peers,key=lambda x:(x[0],-x[1]["week"])):
                if r["id"] in ids or r["game"] in gids:continue
                ids.add(r["id"]);gids.add(r["game"])
                examples.append({"week":r["week"],"player":r["name"],"team":r["team"],"value":r["vals"][m]})
                if len(examples)==5:break
            peer=sample(examples)
            if own or peer:
                entry=players.setdefault(pid,{"name":role["name"],"team":t,"position":pos,"markets":{}})
                entry["markets"][m]={"similar_defenses":own,"similar_players":peer,"prior_average":round(role["avg"],1),"prior_workload":round(role["volume"],1)}
        result[g["id"]]={"week":w,"kickoff_utc":g["kick"].isoformat(),"home":g["home"],"away":g["away"],"teams":teams,"players":players}
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input-dir",type=Path)
    p.add_argument("--output",type=Path,default=Path("data/nfl-similar-matchups.json"))
    p.add_argument("--as-of",type=datetime.fromisoformat)
    a=p.parse_args();now=a.as_of or datetime.now(timezone.utc)
    if now.tzinfo is None:raise SystemExit("Timezone required")
    schedule=read_csv(SCHEDULE,a.input_dir/"schedule.csv" if a.input_dir else None)
    seasons=[int(g["season"]) for g in schedule if g.get("game_type") in ("REG","WC","DIV","CON","SB") and kickoff(g) and kickoff(g)<=now and number(g.get("home_score")) is not None and number(g.get("away_score")) is not None]
    if not seasons:raise SystemExit("No verified completed seasons")
    season=max(seasons)
    if not any(g.get("season")==str(season) and g.get("game_type") in ("REG","WC","DIV","CON","SB") and kickoff(g) and kickoff(g)>=now for g in schedule):
        print("No remaining season games; keep last report.");return
    urls={k:f"{BASE}/stats_{k}/stats_{k}_week_{season}.csv" for k in ("team","player")}
    rows={k:read_csv(url,a.input_dir/(k+".csv") if a.input_dir else None) for k,url in urls.items()}
    # Check source completeness independently of report availability. Recent finals
    # get a 24-hour grace; all older finals must have exact game rows in both feeds.
    from datetime import timedelta
    expected={g["game_id"] for g in schedule if str(g.get("season"))==str(season)
              and g.get("game_type") in ("REG","WC","DIV","CON","SB") and kickoff(g)
              and kickoff(g)<now-timedelta(hours=24)
              and number(g.get("home_score")) is not None and number(g.get("away_score")) is not None}
    for kind,data in rows.items():
        seen={r.get("game_id") for r in data}
        if len(expected-seen)>0:
            raise RuntimeError(f"{kind} feed missing {len(expected-seen)} older final games; retain published report")
    games=build(schedule,rows["team"],rows["player"],season,now)
    if not games or not any(g["teams"] or g["players"] for g in games.values()):raise RuntimeError("No eligible comparisons; retain published report")
    report={"schema_version":1,"season":season,"generated_at_utc":now.isoformat(),"source":"nflverse",
            "source_urls":[SCHEDULE,*urls.values()],"method":"Prior-week data only. Up to five of last ten games with similar pregame EPA profiles or defensive efficiency/positional yards allowed; peers matched on prior workload, same position; minimum three games. Recorded appearances only, descriptive context, no projection adjustments.",
            "games":games}
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,separators=(",",":"),allow_nan=False)+"\n")
    print("Published",len(games),"matchups,",sum(len(g["players"]) for g in games.values()),"player-game rows",a.output.stat().st_size,"bytes")

if __name__=="__main__": main()
