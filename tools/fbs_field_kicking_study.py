"""Research-only FBS pace replay; train on earlier seasons, preserve current forecasts."""
import argparse, csv, gzip, io, json, math, os, urllib.request
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from statistics import mean
from college import project as fbs
from college import pace as live_pace
import re
from collections import Counter

YEARS = (2023, 2024, 2025)
BASE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download"
DRIVES = BASE + "/espn_cfb_drives/drives_{season}.csv.gz"
PACE_START = 2014

def get(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        data = r.read()
    return (gzip.decompress(data) if url.endswith(".gz") else data).decode("utf-8-sig")

def load_drives(raw):
    by_game = defaultdict(lambda: defaultdict(list))
    seen = set()
    for r in csv.DictReader(io.StringIO(raw)):
        gid, tid, did = (r.get(x) for x in ("game_id", "team_id", "drive_id"))
        period = fbs.number(r.get("start_period"))
        plays = fbs.number(r.get("offensive_plays"))
        if not (gid and tid and did and period and 1 <= period <= 4 and plays and 1 <= plays <= 30):
            continue
        key = gid, tid, did
        if key in seen:
            continue
        seen.add(key)
        by_game[gid][tid].append(plays)
    return by_game

def pace_by_game(games, drives):
    # Only complete FBS-v-FBS schedule rows enter team histories, after the
    # production eight-hour guard. Both teams' drive feeds must be usable.
    recent = defaultdict(lambda: deque(maxlen=8))
    order = sorted(games, key=lambda g:(g.time, g.id))
    complete = [g for g in order if g.scores is not None]
    result = {}
    j = 0
    for game in order:
        while j < len(complete) and complete[j].time + fbs.FINAL_GUARD <= game.time:
            prev = complete[j]
            h, a = prev.home_id, prev.away_id
            d = drives.get(prev.id, {})
            for team, opp in ((h, a), (a, h)):
                tl, ol = d.get(team, []), d.get(opp, [])
                if 7 <= len(tl) <= 25 and 7 <= len(ol) <= 25 and 35 <= sum(tl) <= 130 and 35 <= sum(ol) <= 130:
                    recent[team].append((prev.season, len(tl), len(ol), sum(tl), sum(ol)))
            j += 1
        sides = []
        count = []
        for team in (game.home_id, game.away_id):
            hist = [r for r in recent[team] if r[0] == game.season]
            count.append(len(hist))
            weights = [0.9**i for i in range(len(hist))]
            for column, prior in ((1, 12), (2, 12), (3, 67), (4, 67)):
                sides.append((3*prior+sum(w*r[column] for w,r in zip(weights,reversed(hist))))/(3+sum(weights)))
            sides.append(min(len(hist),8))
        if min(count) >= 2:
            sides += [mean((sides[0],sides[1],sides[5],sides[6])),mean((sides[2],sides[3],sides[7],sides[8]))]
            result[game.id] = sides
    return result

def evaluate(rows, raw):
    hits=0; mistakes=0; totals=[]; margins=[]
    for (g,_,_), prediction in zip(rows,raw,strict=True):
        pred = fbs.prediction(prediction)
        m,t = pred["home_margin"], pred["total"]
        actual = g.scores[0] - g.scores[1]
        if m != 0 and actual != 0:
            hits += (m > 0) == (actual > 0)
            mistakes += (m > 0) != (actual > 0)
        totals.append(abs(t-sum(g.scores)))
        margins.append(abs(m-actual))
    return {"winner_hits":hits,"winner_decisions":hits+mistakes,"margin_mae":round(mean(margins),4),"total_mae":round(mean(totals),4)}

TEAMS="https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams?limit=1000"

def parse(raw, lookup, abbr):
    accepted={}
    conflict=set()
    for r in csv.DictReader(io.StringIO(raw)):
        gid,tid,did=(r.get(x) for x in ("game_id","team_id","drive_id"))
        game=lookup.get(gid)
        if not game or tid not in (game.home_id,game.away_id) or not did:
            continue
        period=fbs.number(r.get("start_period"))
        plays=fbs.number(r.get("offensive_plays"))
        if period is None or not 1<=period<=4 or plays is None or not 1<=plays<=30:
            continue
        opp=game.away_id if tid==game.home_id else game.home_id
        code=(r.get("start_text") or "").strip().upper()
        m=re.fullmatch(r"(.+)\s+(\d{1,2})", code)
        pos=None
        if code=="50":
            pos=50
        elif m:
            side,yard=m.group(1),int(m.group(2))
            own=side in abbr.get(tid,set())
            away=side in abbr.get(opp,set())
            if 0<=yard<=50 and own!=away:
                pos=yard if own else 100-yard
        result=(r.get("result") or "").strip().upper()
        key=gid,did
        item=tid,pos,result
        if key in accepted and accepted[key]!=item:
            conflict.add(gid)
        accepted[key]=item
    by_game=defaultdict(lambda:defaultdict(list))
    outcome_counts=Counter()
    for (gid,_), (team,pos,result) in accepted.items():
        if gid not in conflict:
            by_game[gid][team].append((pos,result))
            outcome_counts[result]+=1
    return by_game,outcome_counts

def advanced_by_game(games, observations, pace, use_fg):
    recent=defaultdict(lambda:deque(maxlen=8))
    order=sorted(games,key=lambda g:(g.time,g.id))
    completed=[g for g in order if g.scores is not None]
    i=0
    for g in order:
        while i<len(completed) and completed[i].time+fbs.FINAL_GUARD<=g.time:
            prev=completed[i]
            d=observations.get(prev.id,{})
            h,a=d.get(prev.home_id,[]),d.get(prev.away_id,[])
            for tid, own, opp in ((prev.home_id,h,a),(prev.away_id,a,h)):
                own_pos=[p for p,_ in own if p is not None]
                opp_pos=[p for p,_ in opp if p is not None]
                if min(len(own_pos),len(opp_pos))>=7 and len(own_pos)>=.75*len(own) and len(opp_pos)>=.75*len(opp):
                    made=sum(r=="FG" for _,r in own)
                    missed=sum(r in ("MISSED FG","FG MISSED","BLOCKED FG","FG BLOCKED") for _,r in own)
                    recent[(prev.season,tid)].append((mean(own_pos),mean(opp_pos),made,made+missed))
            i+=1
        if g.id not in pace:
            continue
        home,away=(recent[(g.season,t)] for t in (g.home_id,g.away_id))
        if min(len(home),len(away))<2:
            continue
        sides=[]
        st=[]
        for hist in (home,away):
            w=[.9**n for n in range(len(hist))]
            sides.extend((3*30+sum(ww*r[j] for ww,r in zip(w,reversed(hist))))/(3+sum(w)) for j in (0,1))
            fg_made=sum(ww*r[2] for ww,r in zip(w,reversed(hist)))
            fg_total=sum(ww*r[3] for ww,r in zip(w,reversed(hist)))
            st.extend(((5*.75+fg_made)/(5+fg_total),fg_total))
        sides += [(sides[0]+sides[3])/2,(sides[2]+sides[1])/2]
        yield g.id,(sides,st)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--years",nargs="+",type=int,default=YEARS)
    args=ap.parse_args()
    years=tuple(args.years)
    last=max(years)
    def drive(y):
        if y>=2026: return get(DRIVES.format(season=y).removesuffix(".gz"))
        return get(DRIVES.format(season=y))
    with ThreadPoolExecutor(max_workers=14) as pool:
        def sched(y):
            return fbs.load_games(get(fbs.SCHEDULE.format(season=y)),y)
        schedule_f=[pool.submit(sched,y) for y in range(fbs.FIRST_SEASON,last+1)]
        drive_f=[pool.submit(drive,y) for y in range(PACE_START,last+1)]
        advanced_f=pool.submit(fbs.load_advanced,range(PACE_START,last+1))
        teams_f=pool.submit(get,TEAMS)
        games=[g for fut in schedule_f for g in fut.result()]
        lookup={g.id:g for g in games}
        raw_teams=json.loads(teams_f.result())["sports"][0]["leagues"][0]["teams"]
        abbr={str(r["team"]["id"]):{r["team"]["abbreviation"].upper()} for r in raw_teams if r.get("team",{}).get("abbreviation")}
        full={}
        pos={}
        counts=Counter()
        for fut in drive_f:
            wire=fut.result()
            full.update(live_pace.parse_drives(wire,{g.id:{g.home_id,g.away_id} for g in games}))
            s,c=parse(wire,lookup,abbr);pos.update(s);counts.update(c)
        advanced=advanced_f.result()
    now=datetime.now(timezone.utc)
    pace=live_pace.pace_by_game(games,full,now,fbs.FINAL_GUARD)
    field=dict(advanced_by_game(games,pos,pace,True))
    print("source rows",len(games),len(full),len(pos),len(pace),len(field),len(abbr),counts.most_common(30),flush=True)
    rows=[r for r in fbs.features(games,now,advanced) if r[0].scores is not None]
    def with_extra(entries,mode):
        return [(g,[*x,*((field[g.id][0] if mode==0 else field[g.id][1] if mode==1 else [*field[g.id][0],*field[g.id][1]]) if g.id in field else [0]*(6 if mode==0 else 4 if mode==1 else 10)),int(g.id in field)],r) for g,x,r in entries]
    def fit(train,test,mode):
        return evaluate(test,fbs.predict(fbs.train(with_extra(train,mode)),with_extra(test,mode)))
    for y in years:
        tr=live_pace.extend([r for r in rows if r[0].season<y],pace)
        te=live_pace.extend([r for r in rows if r[0].season==y and r[0].id in field],pace)
        results={"n":len(te),"pace":evaluate(te,fbs.predict(fbs.train(tr),te))}
        for mode,key in enumerate(("field","kicking","field_and_kicking")):
            results[key]=fit(tr,te,mode)
        if y>=2026:
            baseline=fbs.predict(fbs.train(tr),te)
            variant=fbs.predict(fbs.train(with_extra(tr,1)),with_extra(te,1))
            comparisons={"games":0,"current_hits":0,"kicking_margin_hits":0,"kicking_only":0,"current_only":0}
            for (g,_,_),base,alt in zip(te,baseline,variant,strict=True):
                # Keep the original total. Test only the impact of the new margin.
                a=fbs.prediction(base)["home_margin"]; b=fbs.prediction((alt[0],base[1]))["home_margin"]
                actual=g.scores[0]-g.scores[1]
                if not a or not b or not actual: continue
                x,y_hit=(a>0)==(actual>0),(b>0)==(actual>0)
                comparisons["games"]+=1; comparisons["current_hits"]+=x;comparisons["kicking_margin_hits"]+=y_hit
                comparisons["kicking_only"]+=y_hit and not x;comparisons["current_only"]+=x and not y_hit
            results["winner_paired_kicking_margin_only"]=comparisons
        print(y,json.dumps(results),flush=True)
if __name__=="__main__":
    main()

