"""Approved bounded Regular total-only qualified prior-week QBR correction."""
import hashlib,json,math,os
from collections import Counter
from datetime import datetime,timedelta,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from live.qbr_total_inference import SCHEMA,BASE_NAMES,QBR_NAMES,build_profiles,context,predict_delta,team
from live.pregame_capture_guard import LOCK_LEAD
from live.publish_regular_margin import final_ids
from live.game_pregame_observations import dt

VERSION="regular-qbr-total-v1"
SOURCE="nflverse weekly ESPN QBR + score-reconciled NFLverse PBP"
CAP=4.0
MAX_AGE=timedelta(minutes=45)
WEIGHTS=Path(__file__).with_name("qbr_total_weights.json")
PBP_COLUMNS=("game_id","posteam","defteam","play_type","epa","success","cpoe","yardline_100",
             "passer_player_id","rusher_player_id","total_home_score","total_away_score")


def finite(v):return type(v) in (int,float) and math.isfinite(v)


def enabled():return os.environ.get("FOURTHDOWN_REGULAR_QBR_TOTAL")!="off"


def load_weights(path=None):
    try:
        raw=(path or WEIGHTS).read_bytes();a=json.loads(raw)
        if (a.get("schema")!=SCHEMA or type(a.get("target_season")) is not int
                or a.get("trained_through_season")!=a["target_season"]-1
                or type(a.get("training_rows")) is not int or a["training_rows"]<200
                or a.get("feature_names")!=["week"]+[f"{t}_{k}" for t in ("home","away") for k in BASE_NAMES]+[f"{t}_{k}" for t in ("home","away") for k in QBR_NAMES]):return None,None
        return a,hashlib.sha256(raw).hexdigest()
    except (OSError,ValueError,KeyError,TypeError):return None,None


def schedule_kick(s):
    try:return datetime.fromisoformat(str(s["gameday"])+"T"+str(s["gametime"])).replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
    except (KeyError,ValueError,TypeError):return None


def bounded(raw):return round(max(-CAP,min(CAP,raw)),2)


def prepare(data,schedules,pbp,qbr,locks,checked,*,path=None):
    """Precompute only in final generator pass using already loaded current-season PBP.
    A receipt is bound to the exact forecast generation, target identity, artifact,
    source retrieval time and latest completed prior game IDs on both teams."""
    if not enabled():return 0
    weights,digest=load_weights(path)
    stamp=dt(data.get("generated_at_utc"));season,week=data.get("season"),data.get("week")
    if (not weights or weights["target_season"]!=season or type(week) is not int
            or not stamp or not stamp<=checked or checked-stamp>MAX_AGE or not isinstance(locks,list)):return 0
    # Fail closed if a prior game is still in progress/has a recently scheduled kickoff.
    # Completed source final score verification is also required in build_profiles.
    safe_schedules=[]
    for s in schedules:
        if s.get("season")==season and type(s.get("week")) is int and s["week"]<week:
            kick=schedule_kick(s)
            if not kick or kick+timedelta(hours=6)>checked:
                s={**s,"home_score":None,"away_score":None}
        safe_schedules.append(s)
    profiles=build_profiles(safe_schedules,pbp,qbr,season,week)
    ids=Counter(s.get("game_id") for s in safe_schedules);byid={s["game_id"]:s for s in safe_schedules if ids[s.get("game_id")]==1}
    closed=final_ids(locks);n=0
    for g in data.get("games",[]):
        gid=g.get("game_id");s=byid.get(gid);kick=dt(g.get("kickoff_utc"))
        if (not s or not kick or checked>=kick-LOCK_LEAD or gid in closed
                or schedule_kick(s)!=kick or s.get("game_type")!="REG"
                or s.get("home_score") is not None or s.get("away_score") is not None
                or (s.get("season"),s.get("week"))!=(season,week)
                or (g.get("season"),g.get("week"))!=(season,week)
                or (team(s.get("home_team")),team(s.get("away_team")))!=(team(g.get("home")),team(g.get("away")))):continue
        vector,prior=context(s,safe_schedules,profiles,require_latest=True)
        if vector is None:continue
        pred=predict_delta(weights,vector,season)
        if not pred or not all(finite(pred.get(k)) for k in ("base","qbr","delta")):continue
        g["regular_qbr_input"]={"version":VERSION,"source":SOURCE,"artifact_sha256":digest,
            "game_id":gid,"home":g["home"],"away":g["away"],"kickoff_utc":kick.isoformat(),
            "season":season,"week":week,"source_forecast_at_utc":stamp.isoformat(),
            "source_checked_at_utc":checked.isoformat(),"trained_through_season":weights["trained_through_season"],
            "training_rows":weights["training_rows"],"prior_games":prior,"feature_vector":vector,
            "rich_baseline_total":pred["base"],"qbr_candidate_total":pred["qbr"],"raw_delta":pred["delta"],"delta":bounded(pred["delta"])}
        n+=1
    return n


def receipt_valid(g,proof,weights,digest,stamp,now):
    if not isinstance(proof,dict):return False
    kick=dt(g.get("kickoff_utc"));checked=dt(proof.get("source_checked_at_utc"))
    if not kick or not checked or not stamp<=checked<=now<kick-LOCK_LEAD or now-stamp>MAX_AGE:return False
    if (proof.get("version")!=VERSION or proof.get("source")!=SOURCE or proof.get("artifact_sha256")!=digest
            or any(proof.get(k)!=g.get(k) for k in ("game_id","home","away","season","week","kickoff_utc"))
            or dt(proof.get("source_forecast_at_utc"))!=stamp
            or proof.get("season")!=weights["target_season"] or proof.get("trained_through_season")!=weights["trained_through_season"]
            or proof.get("training_rows")!=weights["training_rows"]):return False
    try:
        week=int(g["week"]);prior=proof["prior_games"]
        if set(prior)!={team(g["home"]),team(g["away"])}:return False
        for t,e in prior.items():
            ids=e["prior_game_ids"]
            if not 3<=len(ids)<=5 or len(set(ids))!=len(ids) or ids[-1]!=e["latest_game_id"]:return False
            for gid in ids:
                parts=gid.split("_")
                if (len(parts)!=4 or int(parts[0])!=g["season"] or not 1<=int(parts[1])<week
                        or t not in {team(parts[2]),team(parts[3])}):return False
        p,q,raw,delta=(proof.get(k) for k in ("rich_baseline_total","qbr_candidate_total","raw_delta","delta"))
        if not all(finite(v) for v in (p,q,raw,delta)) or abs(q-p-raw)>1e-8 or delta!=bounded(raw):return False
        recomputed=predict_delta(weights,proof.get("feature_vector",[]),g["season"])
        if not recomputed or any(abs(recomputed[k]-v)>1e-8 for k,v in (("base",p),("qbr",q),("delta",raw))):return False
    except (KeyError,ValueError,TypeError,AttributeError):return False
    return True


def unshift(game):
    """Return post-band center (before QBR), and QBR total delta; validate full
    metadata before simulator or historical band learner consumes it."""
    total,home,away=(game.get(k) for k in ("projected_total","projected_home_score","projected_away_score"))
    if not all(finite(v) for v in (total,home,away)):raise ValueError("Invalid score center")
    meta=game.get("regular_qbr_calibration")
    if meta is None:return total,home,away,0.
    if not isinstance(meta,dict) or meta.get("version")!=VERSION:raise ValueError("Invalid QBR calibration version")
    base,bh,ba,delta=(meta.get(k) for k in ("base_total","base_home_score","base_away_score","delta"))
    proof=meta.get("input")
    if (not all(finite(v) for v in (base,bh,ba,delta)) or abs(delta)>CAP or min(bh,ba)<0
            or abs(total-(base+delta))>.011 or abs(home-round(bh+delta/2,1))>1e-8 or abs(away-round(ba+delta/2,1))>1e-8
            or not isinstance(proof,dict) or proof.get("version")!=VERSION or proof.get("delta")!=delta
            or any(proof.get(k)!=game.get(k) for k in ("game_id","home","away","season","week","kickoff_utc"))):
        raise ValueError("Invalid Regular QBR calibration evidence for "+str(game.get("game_id")))
    return base,bh,ba,delta


def apply(data,history,locks,now,*,path=None,active=None):
    if not (enabled() if active is None else active):return 0
    weights,digest=load_weights(path);stamp=dt(data.get("generated_at_utc"))
    if not weights or not stamp or stamp>now or now-stamp>MAX_AGE or weights["target_season"]!=data.get("season") or not isinstance(locks,list):return 0
    closed=final_ids(locks);n=0
    for g in data.get("games",[]):
        gid=g.get("game_id")
        if gid in closed or g.get("regular_qbr_calibration") or (g.get("season"),g.get("week"))!=(data.get("season"),data.get("week")):continue
        if (g.get("game_ml_shadow") or {}).get("markets",{}).get("game_total",{}).get("active") is True:continue
        proof=g.get("regular_qbr_input")
        if not receipt_valid(g,proof,weights,digest,stamp,now):continue
        base,margin,h,a=(g.get(k) for k in ("projected_total","projected_margin_home","projected_home_score","projected_away_score"))
        delta=proof["delta"]
        if not all(finite(v) for v in (base,margin,h,a)) or min(h,a)<0:continue
        total=round(base+delta,2)
        if total<=abs(margin) or min(h+delta/2,a+delta/2)<0:continue
        meta={"version":VERSION,"base_total":base,"base_home_score":h,"base_away_score":a,"delta":delta,"input":dict(proof)}
        g.update(projected_total=total,projected_home_score=round(h+delta/2,1),projected_away_score=round(a+delta/2,1),regular_qbr_calibration=meta)
        n+=1
        # Only update the matching new-generation history row. Existing historic
        # rows, any frozen/started game, and independent ML fields are untouched.
        for old in history.get("games",[]):
            if old.get("game_id")!=gid or dt(old.get("published_at_utc"))!=stamp:continue
            if all(old.get(k)==v for k,v in (("projected_total",base),("projected_home_score",h),("projected_away_score",a),("projected_margin_home",margin))):
                old.update(projected_total=g["projected_total"],projected_home_score=g["projected_home_score"],projected_away_score=g["projected_away_score"],regular_qbr_calibration=dict(meta))
    return n


def main():
    if not enabled():
        print("Regular QBR total correction disabled");return
    root=Path("data");live=root/"live-v2.json";hist=root/"v2-history.json"
    try:
        data=json.loads(live.read_text());history=json.loads(hist.read_text())
        locks=json.loads((root/"game-official-pregame-locks.json").read_text())["records"]
    except (OSError,ValueError,KeyError):
        print("No verified Regular QBR correction inputs; retaining baseline");return
    n=apply(data,history,locks,datetime.now(timezone.utc))
    if n:
        for path,value in ((live,data),(hist,history)):
            pending=path.with_suffix(".qbr-total.tmp")
            pending.write_text(json.dumps(value,indent=2,allow_nan=False)+"\n")
            pending.replace(path)
    print(f"{VERSION}: {n} eligible Regular totals; margin and ML unchanged")


if __name__=="__main__":main()
