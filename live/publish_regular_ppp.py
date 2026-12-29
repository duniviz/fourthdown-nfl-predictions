"""Approved bounded pace/points-per-play overlay of Regular NFL totals only.

Prior completed regular-season games, identical scrimmage play definition to
the research trial; team points include defense/special teams. No current-week
results, no bookmaker target in the candidate, no changes to frozen records.
"""
import json, math, os
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from live.game_pregame_observations import dt
from live.pregame_capture_guard import LOCK_LEAD
from live.publish_regular_margin import final_ids
from live.publish_regular_qbr import schedule_kick
from live.qbr_total_inference import team

VERSION="regular-ppp-total-v1"
SOURCE="score-reconciled nflverse regular-season PBP and schedule"
PBP_COLUMNS=("game_id","posteam","defteam","play_type","total_home_score","total_away_score")
PLAY_TYPES={"pass","run","qb_kneel","qb_spike"}
BLEND=.5
CAP=4.
MAX_AGE=timedelta(minutes=45)
def enabled():return os.environ.get("FOURTHDOWN_REGULAR_PPP_TOTAL")!="off"
def num(v):return type(v) in (int,float) and math.isfinite(v)
def bounded(delta):return round(max(-CAP,min(CAP,delta)),2)
def weight(i,season,year):return .85**(11-i)*(.5 if year!=season else 1.)

def aggregate(schedules,pbp,season,week,checked):
    # Keep the whole prior schedule in the expected list; missing latest rows
    # must fail closed rather than silently substituting older games.
    prior=[s for s in schedules if s.get("game_type")=="REG" and
           type(s.get("season")) is int and type(s.get("week")) is int and
           (s["season"]==season-1 or (s["season"]==season and s["week"]<week))]
    unique=Counter(s.get("game_id") for s in prior)
    byid={s["game_id"]:s for s in prior if unique[s.get("game_id")]==1 and s.get("game_id")}
    scores=defaultdict(lambda:[None,None]);counts=Counter()
    for p in pbp:
        gid=p.get("game_id")
        if gid not in byid:continue
        s=byid[gid]
        h,a=team(s.get("home_team")),team(s.get("away_team"))
        for i,k in enumerate(("total_home_score","total_away_score")):
            val=p.get(k)
            if num(val):scores[gid][i]=val if scores[gid][i] is None else max(scores[gid][i],val)
        t,o=team(p.get("posteam")),team(p.get("defteam"))
        if p.get("play_type") in PLAY_TYPES and t!=o and {t,o}=={h,a}:
            counts[gid,t]+=1
    verified={}
    for gid,s in byid.items():
        kick=schedule_kick(s);h,a=team(s.get("home_team")),team(s.get("away_team"))
        hs,as_=s.get("home_score"),s.get("away_score")
        if (not kick or kick+timedelta(hours=6)>checked or not all(num(v) and v>=0 for v in (hs,as_))
            or scores[gid]!=[hs,as_] or not (20<=counts[gid,h]<=120 and 20<=counts[gid,a]<=120)):continue
        for t,o,pf,pa in [(h,a,hs,as_),(a,h,as_,hs)]:
            verified[gid,t]={"game_id":gid,"season":s["season"],"week":s["week"],"kickoff_utc":kick.isoformat(),
                "points_for":pf,"points_against":pa,"plays_for":counts[gid,t],"plays_against":counts[gid,o]}
    return prior,verified

def profile(rows,season,week,kick,checked,t):
    if not isinstance(rows,list) or len(rows)!=12:return None
    ids=set();last=None;totals=[0.,0.,0.,0.];den=0.
    for i,r in enumerate(rows):
        if not isinstance(r,dict):return None
        yr,w,gid=r.get("season"),r.get("week"),r.get("game_id")
        when=dt(r.get("kickoff_utc"));parts=str(gid).split("_")
        if (type(yr) is not int or type(w) is not int or not (yr==season-1 or (yr==season and w<week)) or
            not 1<=w<=18 or len(parts)!=4 or not parts[0].isdigit() or not parts[1].isdigit() or
            int(parts[0])!=yr or int(parts[1])!=w or t not in {team(parts[2]),team(parts[3])} or gid in ids or
            not when or when+timedelta(hours=6)>checked or when>=kick or (last is not None and when<=last)):return None
        vals=[r.get(k) for k in ("points_for","points_against","plays_for","plays_against")]
        if not all(num(v) for v in vals) or min(vals[:2])<0 or max(vals[:2])>100 or not all(20<=v<=120 for v in vals[2:]):return None
        wt=weight(i,season,yr);den+=wt
        for j,v in enumerate(vals):totals[j]+=v*wt
        ids.add(gid);last=when
    return [v/den for v in totals]

def estimate(g,proof,stamp,now,check_gate=True):
    if not isinstance(proof,dict) or proof.get("version")!=VERSION or proof.get("source")!=SOURCE:return None
    if any(proof.get(k)!=g.get(k) for k in ("game_id","season","week","home","away","kickoff_utc")) or dt(proof.get("source_forecast_at_utc"))!=stamp:return None
    kick=dt(g.get("kickoff_utc"));checked=dt(proof.get("source_checked_at_utc"))
    if not kick or not stamp or not checked or not stamp<=checked<kick-LOCK_LEAD:return None
    if check_gate and not (checked<=now<kick-LOCK_LEAD and now-stamp<=MAX_AGE):return None
    season,week=g.get("season"),g.get("week")
    if type(season) is not int or type(week) is not int:return None
    h,a=team(g.get("home")),team(g.get("away"));history=proof.get("prior_games")
    if not isinstance(history,dict) or set(history)!={h,a} or h==a:return None
    H=profile(history[h],season,week,kick,checked,h);A=profile(history[a],season,week,kick,checked,a)
    if not H or not A:return None
    hp=(H[2]+A[3])/2;ap=(A[2]+H[3])/2
    hpp=(H[0]/H[2]+A[1]/A[3])/2;app=(A[0]/A[2]+H[1]/H[3])/2
    return {"home_plays":hp,"away_plays":ap,"home_points_per_play":hpp,"away_points_per_play":app,"candidate_total":hp*hpp+ap*app}

def prepare(data,schedules,pbp,locks,checked):
    stamp=dt(data.get("generated_at_utc"));season,week=data.get("season"),data.get("week")
    if not enabled() or not isinstance(locks,list) or type(season) is not int or type(week) is not int or not stamp or not stamp<=checked or checked-stamp>MAX_AGE:return 0
    prior,verified=aggregate(schedules,pbp,season,week,checked)
    count=Counter(s.get("game_id") for s in schedules);byid={s["game_id"]:s for s in schedules if count[s.get("game_id")]==1 and s.get("game_id")}
    closed=final_ids(locks);n=0
    for g in data.get("games",[]):
        gid=g.get("game_id");s=byid.get(gid);kick=dt(g.get("kickoff_utc"))
        if (gid in closed or not s or not kick or checked>=kick-LOCK_LEAD or schedule_kick(s)!=kick or
            s.get("game_type")!="REG" or s.get("home_score") is not None or s.get("away_score") is not None or
            (s.get("season"),s.get("week"))!=(season,week) or (g.get("season"),g.get("week"))!=(season,week) or
            (team(s.get("home_team")),team(s.get("away_team")))!=(team(g.get("home")),team(g.get("away")))):continue
        history={}
        for t in (team(g["home"]),team(g["away"])):
            relevant=[x for x in prior if t in (team(x.get("home_team")),team(x.get("away_team")))]
            if any(not schedule_kick(x) for x in relevant):break
            games=sorted(relevant,key=schedule_kick)[-12:]
            if len(games)!=12 or any((x.get("game_id"),t) not in verified for x in games):break
            history[t]=[verified[x["game_id"],t] for x in games]
        if len(history)!=2:continue
        proof={**{k:g[k] for k in ("game_id","season","week","home","away","kickoff_utc")},
              "version":VERSION,"source":SOURCE,"source_forecast_at_utc":stamp.isoformat(),"source_checked_at_utc":checked.isoformat(),
              "prior_games":history}
        candidate=estimate(g,proof,stamp,checked)
        if candidate is None:continue
        g["regular_ppp_input"]={**proof,**candidate};n+=1
    return n

def proof_valid(g,proof,stamp,now,check_gate=True):
    c=estimate(g,proof,stamp,now,check_gate)
    return c is not None and all(num(proof.get(k)) and abs(proof[k]-v)<1e-8 for k,v in c.items())

def unshift(game):
    total,h,a=(game.get(k) for k in ("projected_total","projected_home_score","projected_away_score"))
    if not all(num(v) for v in (total,h,a)):raise ValueError("Invalid PPP score center")
    m=game.get("regular_ppp_calibration")
    if m is None:return total,h,a,0.
    if not isinstance(m,dict) or m.get("version")!=VERSION or m.get("blend")!=BLEND:raise ValueError("Invalid PPP calibration version")
    b,bh,ba,delta=(m.get(k) for k in ("base_total","base_home_score","base_away_score","delta"));proof=m.get("input")
    stamp=dt(proof.get("source_forecast_at_utc")) if isinstance(proof,dict) else None
    if (not all(num(v) for v in (b,bh,ba,delta)) or abs(delta)>CAP or min(bh,ba)<0 or
        not stamp or not proof_valid(game,proof,stamp,stamp,False) or
        delta!=bounded(BLEND*(proof["candidate_total"]-b)) or abs(total-(b+delta))>.011 or
        abs(h-round(bh+delta/2,1))>1e-8 or abs(a-round(ba+delta/2,1))>1e-8):raise ValueError("Invalid Regular PPP calibration evidence")
    return b,bh,ba,delta

def apply(data,history,locks,now,active=None):
    if not (enabled() if active is None else active) or not isinstance(locks,list):return 0
    stamp=dt(data.get("generated_at_utc"))
    if not stamp or stamp>now or now-stamp>MAX_AGE:return 0
    closed=final_ids(locks);n=0
    for g in data.get("games",[]):
        if g.get("game_id") in closed or g.get("regular_ppp_calibration") is not None or (g.get("season"),g.get("week"))!=(data.get("season"),data.get("week")):continue
        if (g.get("game_ml_shadow") or {}).get("markets",{}).get("game_total",{}).get("active") is True:continue
        proof=g.get("regular_ppp_input")
        if not proof_valid(g,proof,stamp,now):continue
        base,margin,h,a=(g.get(k) for k in ("projected_total","projected_margin_home","projected_home_score","projected_away_score"))
        if not all(num(v) for v in (base,margin,h,a)) or min(h,a)<0:continue
        delta=bounded(BLEND*(proof["candidate_total"]-base));total=round(base+delta,2)
        if total<=abs(margin) or min(h+delta/2,a+delta/2)<0:continue
        meta={"version":VERSION,"blend":BLEND,"base_total":base,"base_home_score":h,"base_away_score":a,"delta":delta,"input":dict(proof)}
        g.update(projected_total=total,projected_home_score=round(h+delta/2,1),projected_away_score=round(a+delta/2,1),regular_ppp_calibration=meta);n+=1
        for old in history.get("games",[]):
            if old.get("game_id")!=g.get("game_id") or dt(old.get("published_at_utc"))!=stamp:continue
            if all(old.get(k)==v for k,v in (("projected_total",base),("projected_home_score",h),("projected_away_score",a),("projected_margin_home",margin))):
                old.update(projected_total=total,projected_home_score=g["projected_home_score"],projected_away_score=g["projected_away_score"],regular_ppp_calibration=meta)
    return n

def main():
    if not enabled():print("Regular PPP total correction disabled");return
    root=Path("data");live=root/"live-v2.json";hist=root/"v2-history.json"
    try:
        data=json.loads(live.read_text());history=json.loads(hist.read_text());locks=json.loads((root/"game-official-pregame-locks.json").read_text())["records"]
    except (OSError,ValueError,KeyError):print("No verified PPP inputs; retaining incumbent");return
    n=apply(data,history,locks,datetime.now(timezone.utc))
    if n:
        for path,value in ((live,data),(hist,history)):
            pending=path.with_suffix(".ppp-total.tmp");pending.write_text(json.dumps(value,indent=2,allow_nan=False)+"\n");pending.replace(path)
    print(f"{VERSION}: {n} eligible Regular totals; winner, margin and ML unchanged")
if __name__=="__main__":main()
