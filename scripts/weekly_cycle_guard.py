
"""Gate weekly NFL learning by a recent completed regular-season week, not green runs.

Receipts attest to *work actually performed*, distinct from routine grading artifacts.
No historical locks, forecasts, or outcome records are created by this module.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from zoneinfo import ZoneInfo

CENTRAL=ZoneInfo("America/Chicago")
EASTERN=ZoneInfo("America/New_York")
EVALUATION=Path("data/tuesday-evaluation-receipt.json")
CYCLE=Path("data/weekly-ml-cycle-receipt.json")
PROOF=Path("data/weekly-learning-evidence.json")
RESULTS=Path("data/player-results.json")
CALIBRATION=Path("data/player-calibration.json")
WEIGHTS=Path("data/player-weight-learning.json")
HISTORY=Path("data/player-history.json")
WINDOW_BUFFER=timedelta(hours=4)
FORECAST_PUBLISH_BUFFER=timedelta(minutes=90)
MAX_AGE=timedelta(days=4)

def stamp(v):
    try:
        d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (TypeError,ValueError):
        return None

def finite(v):
    try:
        x=float(v)
        return x if math.isfinite(x) else None
    except (TypeError,ValueError,OverflowError):
        return None

def read(path):
    try:
        v=json.loads(path.read_text())
        return v if isinstance(v,dict) else {}
    except (OSError,ValueError,TypeError):
        return {}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def window(now,event):
    if event not in ("schedule","push"):
        return event in ("workflow_dispatch","workflow_run")
    local=now.astimezone(CENTRAL)
    return (local.weekday()==1 and local.hour>=6) or local.weekday()==2 or (local.weekday()==3 and local.hour<12)

def kickoff(r):
    direct=stamp(r.get("kickoff_utc"))
    if direct:
        return direct
    try:
        d=datetime.fromisoformat(f"{r['gameday']}T{r['gametime']}")
        return d.replace(tzinfo=EASTERN).astimezone(timezone.utc)
    except (TypeError,ValueError,KeyError):
        return None

def nfl_season(now):
    d=now.astimezone(CENTRAL)
    return d.year-(d.month<3)

def target_week(schedule,now,buffer=WINDOW_BUFFER):
    """Latest actual scheduled REG week, never just the newest graded week."""
    season=nfl_season(now)
    games=[]
    for r in schedule:
        if not isinstance(r,dict) or str(r.get("season"))!=str(season):
            continue
        if str(r.get("status","")).lower() in ("cancelled","canceled") or not all(r.get(k) for k in ("game_id","home_team","away_team")):
            continue
        if r.get("game_type")=="PRE":
            continue
        k=kickoff(r)
        if k is None:
            # A future date with unknown time cannot be considered safe.
            try:
                day=datetime.fromisoformat(str(r["gameday"])).date()
            except (KeyError,ValueError):
                return None
            if day>=now.astimezone(EASTERN).date():
                return None
            if r.get("game_type")=="REG":
                return None
            continue
        games.append((r,k))
    if not games or len({str(r["game_id"]) for r,k in games})!=len(games):
        return None
    reg=[(r,k) for r,k in games if r.get("game_type")=="REG"]
    past=[(r,k) for r,k in reg if k<now]
    if not past:
        return None
    try:
        wk=max(int(r["week"]) for r,k in past)
        block=[(r,k) for r,k in reg if int(r["week"])==wk]
    except (KeyError,TypeError,ValueError):
        return None
    if not 1<=wk<=18 or not block:
        return None
    latest=max(k for r,k in block)
    if now-latest<timedelta(hours=6) or now-latest>MAX_AGE:
        return None
    if any(finite(r.get("home_score")) is None or finite(r.get("away_score")) is None for r,k in block):
        return None
    # If a later week has started, it is not safe to redo an earlier training cycle.
    future=[k for r,k in games if k>latest and r.get("game_type")!="PRE"]
    if not future:
        return None
    next_kick=min(future)
    if next_kick-now<buffer:
        return None
    return {"season":season,"week":wk,"last_kickoff_utc":latest.isoformat(),
            "next_kickoff_utc":next_kick.isoformat(),
            "games":{str(r["game_id"]):k.isoformat() for r,k in block}}

def resolve_target(now,buffer=WINDOW_BUFFER):
    if now.astimezone(CENTRAL).month in (3,4,5,6,7):
        return None
    import nflreadpy as nfl
    return target_week(nfl.load_schedules([nfl_season(now)]).to_dicts(),now,buffer)

def same_target(row,target):
    return bool(isinstance(row,dict) and row.get("season")==target["season"] and row.get("week")==target["week"]
                and stamp(row.get("last_kickoff_utc"))==stamp(target["last_kickoff_utc"]))

def proof_valid(proof,target,now,started=None):
    p=stamp(proof.get("generated_at_utc"))
    try:
        return bool(proof.get("week_tested")==f"{target['season']}_week_{target['week']}"
                    and p and stamp(target["last_kickoff_utc"])<p<=now
                    and (started is None or p>=started)
                    and proof.get("frozen_forecasts_only") is True
                    and proof.get("post_kickoff_forecasts_excluded") is True
                    and proof.get("verified_player_results_source")=="data/player-results.json"
                    and proof.get("verified_game_results_source")=="data/game-official-results.json"
                    and proof.get("forecast_archive_source")=="data/weekly-shadow-forecasts.json"
                    and int(proof.get("matched_player_game_markets",0))>0
                    and int(proof.get("completed_games_tested",0))>0
                    and any(int(x.get("matched_observations",0))>0 and finite(x.get("production_mae")) is not None and finite(x.get("challenger_mae")) is not None for x in proof.get("paired_challenger_comparisons",[]) if isinstance(x,dict)))
    except (TypeError,ValueError):
        return False

def evaluation_valid(receipt,target,now):
    at=stamp(receipt.get("completed_at_utc"))
    start=stamp(receipt.get("started_at_utc"))
    graded=stamp(receipt.get("player_results_generated_at_utc"))
    try:
        return bool(receipt.get("schema_version")==1 and same_target(receipt,target)
                    and receipt.get("workflow_run_id") and at and start and graded
                    and stamp(target["last_kickoff_utc"])<start<=graded<=at<=now
                    and int(receipt.get("matched_player_markets",0))>0
                    and isinstance(receipt.get("graded_games"),list) and receipt["graded_games"]
                    and isinstance(receipt.get("captured_games"),list)
                    and set(receipt["graded_games"])<=set(receipt["captured_games"])<=set(target["games"]))
    except (TypeError,ValueError):
        return False

def plan(role,event,target,now,proof,receipt,trigger_run_id=""):
    if target is None or not window(now,event) or proof_valid(proof,target,now):
        return False
    done=evaluation_valid(receipt,target,now)
    if role=="evaluation":
        return not done
    if not done:
        return False
    return event!="workflow_run" or str(receipt.get("workflow_run_id"))==str(trigger_run_id)

def player_pairs(history,results,target):
    """Check only actual grades joined to a pregame same-key forecast with the same projection."""
    eligible={}
    expected=set()
    games=target["games"]
    for r in history.get("players",[]):
        gid=str(r.get("game_id")); k=stamp(r.get("kickoff_utc") or r.get("kickoff"))
        forecast=stamp(r.get("forecast_captured_at_utc") or r.get("captured_at"))
        quote=stamp(r.get("dk_quote_time") or r.get("dk_captured_at"))
        if gid not in games or k!=stamp(games[gid]) or not forecast or not forecast<k:
            continue
        if r.get("dk_line") is not None and (not quote or not quote<k):
            continue
        key=(gid,str(r.get("player_id")),str(r.get("stat_key")))
        val=finite(r.get("projection"))
        if "None" in key or not all(key) or val is None:
            continue
        expected.add(gid)
        eligible.setdefault(key,set()).add(val)
    matched=set()
    for r in results.get("rows",[]):
        key=(str(r.get("game_id")),str(r.get("player_id")),str(r.get("stat_key")))
        if r.get("dnp") or r.get("played") is False or finite(r.get("actual")) is None:
            continue
        if key in eligible and finite(r.get("projection")) in eligible[key]:
            matched.add(key)
    graded={key[0] for key in matched}
    return len(matched),sorted(expected),sorted(graded)

def evaluation_receipt(target,started,now,run_id,event,results,calibration,weights,history):
    generated=stamp(results.get("generated_at_utc"))
    learned=stamp(weights.get("updated_at_utc"))
    if not (generated and learned and started<=generated<=learned<=now and
            generated==stamp(calibration.get("generated_at_utc")) and isinstance(calibration.get("markets"),list)
            and calibration["markets"] and isinstance(weights.get("weights"),dict) and weights["weights"]):
        raise ValueError("Player evaluation outputs not freshly generated together")
    n,expected,graded=player_pairs(history,results,target)
    if not n:
        raise ValueError("No verified pregame player grades for exact target week")
    return {"schema_version":1,"season":target["season"],"week":target["week"],"last_kickoff_utc":target["last_kickoff_utc"],
            "next_kickoff_utc":target["next_kickoff_utc"],"workflow_run_id":str(run_id),"event":event,
            "started_at_utc":started.isoformat(),"completed_at_utc":now.isoformat(),
            "player_results_generated_at_utc":generated.isoformat(),"matched_player_markets":n,
            "captured_games":expected,"graded_games":graded,"missing_captured_games":sorted(set(expected)-set(graded))}

def cycle_receipt(target,started,now,run_id,evaluation,proof,proof_sha):
    if not evaluation_valid(evaluation,target,now) or not proof_valid(proof,target,now,started):
        raise ValueError("No fresh exact target-week frozen paired proof")
    return {"schema_version":1,"season":target["season"],"week":target["week"],"last_kickoff_utc":target["last_kickoff_utc"],
            "next_kickoff_utc":target["next_kickoff_utc"],"workflow_run_id":str(run_id),
            "completed_at_utc":now.isoformat(),"proof_generated_at_utc":proof["generated_at_utc"],
            "proof_sha256":proof_sha,"evaluation_run_id":str(evaluation["workflow_run_id"])}

def forecast_valid(receipt,proof,proof_sha,trigger_run_id,now):
    try:
        last=stamp(receipt.get("last_kickoff_utc"))
        next_kick=stamp(receipt.get("next_kickoff_utc"))
        done=stamp(receipt.get("completed_at_utc"))
        p=stamp(receipt.get("proof_generated_at_utc"))
        return bool(receipt.get("schema_version")==1 and trigger_run_id
                    and str(receipt.get("workflow_run_id"))==str(trigger_run_id)
                    and receipt.get("evaluation_run_id") and last and done and p and next_kick
                    and last<p<=done<=now and now+FORECAST_PUBLISH_BUFFER<=next_kick and now-last<=MAX_AGE
                    and receipt.get("proof_sha256")==proof_sha
                    and receipt.get("proof_generated_at_utc")==proof.get("generated_at_utc")
                    and proof_valid(proof,receipt,now))
    except (KeyError,TypeError,ValueError):
        return False

def write(path,value):
    path.write_text(json.dumps(value,indent=2)+"\n")

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command",choices=("window","plan","record-evaluation","record-cycle","forecast-trigger"))
    ap.add_argument("--role",choices=("evaluation","weekly"))
    ap.add_argument("--event",default="schedule")
    ap.add_argument("--run-id",default="")
    ap.add_argument("--trigger-run-id",default="")
    ap.add_argument("--target")
    ap.add_argument("--started")
    ap.add_argument("--output-file")
    args=ap.parse_args(argv)
    now=datetime.now(timezone.utc)
    if args.command=="window":
        return 0 if window(now,args.event) else 1
    if args.command=="forecast-trigger":
        if not PROOF.is_file():
            return 1
        return 0 if forecast_valid(read(CYCLE),read(PROOF),digest(PROOF),args.trigger_run_id,now) else 1
    if args.command=="plan":
        target=resolve_target(now) if window(now,args.event) else None
        due=plan(args.role,args.event,target,now,read(PROOF),read(EVALUATION),args.trigger_run_id)
        if args.output_file:
            with open(args.output_file,"a") as o:
                o.write(f"run={str(due).lower()}\n")
                if due:
                    o.write("target="+json.dumps(target,separators=(",",":"))+"\n")
                    o.write("started="+now.isoformat()+"\n")
        print("Weekly cycle",args.role,"due" if due else "not due")
        return 0
    if not args.target or not args.started or not args.run_id:
        raise ValueError("Missing validated plan or run identity")
    target=json.loads(args.target);started=stamp(args.started)
    latest=resolve_target(now,buffer=timedelta(seconds=1))
    if not latest or not same_target(target,latest) or target["games"]!=latest["games"] or started is None:
        raise ValueError("Weekly schedule/target changed during execution")
    target=latest
    if args.command=="record-evaluation":
        write(EVALUATION,evaluation_receipt(target,started,now,args.run_id,args.event,read(RESULTS),read(CALIBRATION),read(WEIGHTS),read(HISTORY)))
    else:
        write(CYCLE,cycle_receipt(target,started,now,args.run_id,read(EVALUATION),read(PROOF),digest(PROOF)))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
