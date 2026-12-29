"""Grade archived pregame player yardage forecasts against completed NFL games."""
import json
import sys
import math
import time
from datetime import datetime,timedelta,timezone
from pathlib import Path
import nflreadpy as nfl
from live.player_research import METRICS
from live import td_receipts
from scripts.pending_player_grades import load_pending, identity

def select_frozen_ml_pairs(observations):
    """Select the latest verified pair saved within 30 minutes before kickoff."""
    def parsed(value):
        try:
            t=datetime.fromisoformat(str(value).replace("Z","+00:00"))
            return t.astimezone(timezone.utc) if t.tzinfo else None
        except (ValueError,TypeError): return None
    found={}
    for row in observations:
        if not isinstance(row,dict) or not isinstance(row.get("player_ml_shadow"),dict): continue
        key=(str(row.get("game_id")),str(row.get("player_id")),str(row.get("stat_key")))
        if not all(key) or "None" in key: continue
        kickoff=parsed(row.get("kickoff_utc") or row.get("kickoff"))
        forecast=parsed(row.get("forecast_captured_at_utc") or row.get("captured_at"))
        saved=parsed(row.get("saved_at_utc"))
        if not kickoff or not forecast or not saved: continue
        cutoff=kickoff-timedelta(minutes=30)
        if not forecast<=saved<kickoff or saved<cutoff: continue
        when=(saved,forecast)
        if key not in found or when>found[key][0]:
            found[key]=(when,row["player_ml_shadow"])
    return found


def main(*, postgame=False):
    archive=Path("data/player-history.json")
    observations=json.loads(archive.read_text()).get("players",[])
    snapshots=Path("data/pregame-snapshots.json")
    td_rows=json.loads(snapshots.read_text()).get("td_research_receipts",[]) if snapshots.exists() else []
    previous_results=Path("data/player-results.json")
    previous_doc=json.loads(previous_results.read_text()) if previous_results.exists() else {}
    td_previous_doc=previous_doc.get("td_research",{})
    td_previous=td_previous_doc.get("rows",[])
    # Historical observations remain append-only, but each player/game/market
    # contributes exactly one closest eligible pre-kickoff record to grading.
    # Never select a quote or forecast captured after kickoff.
    def parsed(value):
        try:
            d=datetime.fromisoformat(str(value).replace("Z","+00:00"))
            return d.astimezone(timezone.utc) if d.tzinfo else None
        except (ValueError,TypeError):
            return None

    latest={}
    paired_latest=select_frozen_ml_pairs(observations)
    for row in observations:
        kickoff=parsed(row.get("kickoff_utc") or row.get("kickoff"))
        forecast=parsed(row.get("forecast_captured_at_utc") or row.get("captured_at"))
        quote=parsed(row.get("dk_quote_time") or row.get("dk_captured_at"))
        if not kickoff or not forecast or not forecast<kickoff:
            continue
        if row.get("dk_line") is not None and (not quote or not quote<kickoff):
            continue
        key=(str(row.get("game_id")),str(row.get("player_id")),str(row.get("stat_key")))
        if not all(key) or "None" in key:
            continue
        candidate=(forecast,quote or forecast)
        if key not in latest or candidate>latest[key][0]:
            latest[key]=(candidate,row)
    rows=[entry[1] for entry in latest.values()]
    if postgame:
        pending=load_pending()
        if not pending:
            print("No verified recent finals awaiting official player stats")
            return
        previous_ids={identity(row) for row in previous_doc.get("rows",[])}
        rows=[row for row in rows if row["game_id"] in pending and identity(row) not in previous_ids]
        # TD receipts remain in the normal evaluation pipeline; this narrow
        # catch-up adds missing player actuals only.
        td_rows=[]
    print(f"Selected {len(rows)} official pregame snapshots from {len(observations)} observations")
    seasons=sorted({int(x["game_id"].split("_")[0]) for x in rows+td_rows if x.get("game_id")})
    actual={}
    td_schedules=[];td_stats=[];td_pbp=[]
    for season in seasons:
        for attempt in range(3):
            try:
                schedules=nfl.load_schedules([season]).to_dicts()
                stats=nfl.load_player_stats([season],summary_level="week").to_dicts()
                break
            except (ConnectionError, TimeoutError, OSError) as exc:
                if attempt == 2:
                    print(f"WARNING: nflverse download failed for {season}; preserving existing player grading: {exc}")
                    return
                time.sleep(2 ** attempt)
        td_schedules.extend(schedules)
        td_stats.extend(stats)
        # Use one extra public PBP load only where an anytime scorer receipt
        # is final and still lacks a complete grade. No new scheduled workflow.
        final_ids={str(g.get("game_id")) for g in schedules if g.get("home_score") is not None and g.get("away_score") is not None}
        finished_ids={td_receipts.identity(x.get("receipt",{})) for x in td_previous if x.get("status")=="graded"}
        needed={x["game_id"] for x in td_rows if x.get("stat_key")=="anytime_td" and x.get("game_id") in final_ids and td_receipts.identity(x) not in finished_ids}
        if needed:
            try:
                import polars as pl
                td_pbp.extend(nfl.load_pbp([season]).select(td_receipts.PBP_COLUMNS).filter(pl.col("game_id").is_in(list(needed))).to_dicts())
            except Exception as exc:
                print(f"WARNING: TD scorer evidence unavailable for {season}; leave incomplete games ungraded: {exc}")
        completed={(int(g["week"]),g["home_team"],g["away_team"]):str(g["game_id"]) for g in schedules
            if g.get("game_type")=="REG" and g.get("home_score") is not None and g.get("away_score") is not None}
        for r in stats:
            try:
                week=int(r["week"]); team=str(r.get("team") or "");opp=str(r.get("opponent_team") or "")
                game_id=completed.get((week,team,opp)) or completed.get((week,opp,team))
                if game_id:
                    for stat, _, _ in METRICS:
                        val=r.get(stat)
                        if val is not None and math.isfinite(float(val)):
                            actual[(game_id,str(r.get("player_id")),stat)]=float(val)
            except (TypeError,ValueError,KeyError):continue
    out=[]
    for x in rows:
        key=(str(x.get("game_id")),str(x.get("player_id")),str(x.get("stat_key")))
        if key not in actual:continue
        proj=float(x["projection"]); observed=actual[key]
        line=x.get("dk_line")
        result={"game_id":key[0],"player_id":key[1],"player":x.get("player"),
            "team":x.get("team"),"market":x.get("market"),"stat_key":key[2],
            "projection":proj,"actual":observed,"error":round(observed-proj,1),
            "dk_line":float(line) if line is not None and str(line).strip() and float(line)>0 else None,"recommended_side":None,"recommendation_result":"not_available"}
        if key in paired_latest:
            pair=paired_latest[key][1]
            result["player_ml_pair"]=pair
            try:
                baseline=float(pair["baseline"]);candidate=float(pair["candidate"])
                if all(math.isfinite(v) and v>=0 for v in (baseline,candidate,observed)):
                    baseline_error=abs(observed-baseline)
                    candidate_error=abs(observed-candidate)
                    result["ml_comparison"]={
                        "baseline_projection":round(baseline,1),
                        "ml_projection":round(candidate,1),
                        "baseline_absolute_error":round(baseline_error,1),
                        "ml_absolute_error":round(candidate_error,1),
                        "ml_closer":candidate_error<baseline_error,
                        "graded_against":"verified_final_player_stat"
                    }
            except (KeyError,TypeError,ValueError,OverflowError):
                pass
        trial=x.get("qb_replacement_trial")
        if isinstance(trial,dict) and isinstance(trial.get("original_projection"),(int,float)):
            result["qb_replacement_trial"]={**trial,
                "original_absolute_error":round(abs(observed-trial["original_projection"]),1),
                "trial_absolute_error":round(abs(observed-proj),1)}
        # Grade only a stored pregame line and an explicit stored recommendation.
        if result["dk_line"] is not None and str(x.get("recommended_side") or "").strip().lower() in ("over","under"):
            line=float(line);side=str(x["recommended_side"]).strip().lower()
            result["dk_line"]=line;result["recommended_side"]=side
            result["recommendation_result"]="push" if observed==line else (
                "hit" if (observed>line)==(side=="over") else "miss")
        out.append(result)
    if postgame:
        if not out:
            print("Final player statistics not yet available from nflverse; retry next collection")
            return
        out=previous_doc.get("rows",[])+out
    # Market-level bias is learned only from saved forecasts. It feeds the next
    # run and is applied by player_research only after a minimum sample is met.
    grouped={}
    for row in out:
        key=row["stat_key"]
        grouped.setdefault(key,[]).append(float(row["error"]))
    markets=[]
    for key,errors in sorted(grouped.items()):
        n=len(errors)
        mae=sum(abs(v) for v in errors)/n
        mean=sum(errors)/n
        markets.append({"stat_key":key,"sample_size":n,"mean_error":round(mean,2),
                        "mae":round(mae,2),"active":n>=40,
                        "probability_calibrated":False,
                        "note":"Residual bias is tracked after 40 forecasts. Probability calibration for betting recommendations is not established by residual MAE alone."})
    generated=datetime.now(timezone.utc).isoformat()
    result_doc={"generated_at_utc":generated,"note":"Only archived pregame projections; missing player stats and absent DK lines are not graded","rows":out}
    if postgame and "td_research" in previous_doc:
        result_doc["td_research"]=td_previous_doc
    elif td_rows:
        # Missing an earlier receipt indicates an incomplete snapshot archive;
        # preserve previous evidence rather than silently erasing graded rows.
        receipt_ids={td_receipts.identity(x) for x in td_rows}
        previous_ids={td_receipts.identity(x.get("receipt",{})) for x in td_previous}
        if previous_ids<=receipt_ids:
            result_doc["td_research"]=td_receipts.grade(td_rows,td_schedules,td_stats,td_pbp,td_previous)
        else:
            print("WARNING: TD snapshot archive incomplete; preserving previous research grading")
            result_doc["td_research"]=td_previous_doc
    elif td_previous:
        result_doc["td_research"]=td_previous_doc
    Path("data/player-results.json").write_text(json.dumps(result_doc,indent=2)+"\n")
    if not postgame:
        Path("data/player-calibration.json").write_text(json.dumps({
            "generated_at_utc":generated,
            "method":"Market-level mean residual from archived pregame forecasts. This is not probability calibration; recommendation probability gates remain off until separately validated.",
            "markets":markets},indent=2)+"\n")
    print(f"Graded {len(out)} archived player forecasts; no recommendations inferred")
if __name__=="__main__":main(postgame="--postgame" in sys.argv[1:])

