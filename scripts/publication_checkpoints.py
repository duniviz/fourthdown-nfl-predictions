"""Read-only secondary publication checkpoints; no dispatch, API calls or model changes."""
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from scripts.verify_weekly_learning_evidence import build_evidence

DATA = Path(__file__).resolve().parents[1] / "data"
CENTRAL = ZoneInfo("America/Chicago")
FILES = {
    "schedule": "espn-scoreboard-backup.json",
    "weekly": "weekly-learning-evidence.json",
    "weekly_receipt": "weekly-ml-cycle-receipt.json",
    "games": "game-official-results.json",
    "players": "player-results.json",
    "forecasts": "weekly-shadow-forecasts.json",
    "desk": "research-prop-desk.json",
    "dk_games": "dk-game-odds.json",
    "dk_players": "dk-odds.json",
}

def obj(x):
    return x if isinstance(x, dict) else {}

def rows(doc, key):
    raw = obj(doc).get(key)
    return [r for r in raw if isinstance(r, dict)] if isinstance(raw, list) else []

def ts(value):
    if not isinstance(value, str):
        return None
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo else None
    except ValueError:
        return None

def result(check, status, detail, target=None):
    return dict(check=check, status=status, detail=detail, target=target)

def regular_schedule(doc, now):
    """Fresh independent scoreboard only. No fabricated offseason expectations."""
    stamp = ts(obj(doc).get("updated_at_utc"))
    if not stamp or not stamp <= now or now - stamp > timedelta(hours=36):
        return None, []
    events = []
    for e in rows(doc, "events"):
        kickoff = ts(e.get("date"))
        season = obj(e.get("season"))
        year, week = season.get("year"), obj(e.get("week")).get("number")
        if (kickoff and season.get("type") == 2 and type(year) is int and
            type(week) is int and 1 <= week <= 18):
            events.append(((year, week), kickoff))
    # If two regular slates overlap in an independent feed, use the first
    # not-yet-started one, not a stale live projection's week.
    future = [(key, k) for key, k in events if now < k <= now + timedelta(days=7)]
    if not future:
        return None, events
    key, _ = min(future, key=lambda row: row[1])
    return key, events

def prior_rows(doc, key, prior):
    prefix = f"{prior[0]}_{prior[1]:02d}_"
    return [r for r in rows(doc,key) if str(r.get("game_id", "")).startswith(prefix)
            or str(r.get("game_id", "")).startswith(f"{prior[0]}_{prior[1]}_")]

def proof_week(value):
    if not isinstance(value, str):
        return None
    pieces = value.split("_week_")
    try:
        return (int(pieces[0]), int(pieces[1])) if len(pieces) == 2 else None
    except ValueError:
        return None

def positive_int(v):
    return type(v) is int and v > 0

def run_id(v):
    return positive_int(v) or (isinstance(v,str) and v.isdecimal() and int(v)>0)

def valid_proof(proof):
    return (positive_int(proof.get("matched_player_game_markets")) and
            positive_int(proof.get("completed_games_tested")) and
            proof.get("frozen_forecasts_only") is True and
            proof.get("post_kickoff_forecasts_excluded") is True and
            proof.get("verified_player_results_source")=="data/player-results.json" and
            proof.get("verified_game_results_source")=="data/game-official-results.json" and
            proof.get("forecast_archive_source")=="data/weekly-shadow-forecasts.json" and
            any(positive_int(r.get("matched_observations")) for r in rows(proof,"paired_challenger_comparisons")))

def inspect(data, now):
    key, events = regular_schedule(data.get("schedule"), now)
    if not key:
        return [result("secondary_checkpoints", "not_due", "No fresh confirmed regular-season slate in next seven days; no publication deadline inferred.")]
    year, week = key
    target = f"{year}_week_{week}"
    prior = year, week-1
    expected = f"{year}_week_{week-1}"
    first = min(k for wk,k in events if wk == key).astimezone(CENTRAL)
    # Tuesday preceding this slate (including a Monday-only residual slate).
    tuesday = first.date() - timedelta(days=(first.weekday()-1) % 7)
    deadline = datetime.combine(tuesday, datetime.min.time(), CENTRAL) + timedelta(hours=14)
    out = []
    if week == 1:
        out.append(result("weekly_learning", "not_due", "Opening regular-season week has no prior same-season week.", target))
    elif now < deadline:
        out.append(result("weekly_learning", "pending", f"Allow grading/training through {deadline.isoformat()}.", expected))
    else:
        proof = obj(data.get("weekly"))
        got, stamp = proof_week(proof.get("week_tested")), ts(proof.get("generated_at_utc"))
        prior_games=prior_rows(data.get('games'),'rows',prior)
        last_kick=max((ts(r.get('kickoff_utc')) for r in prior_games if ts(r.get('kickoff_utc'))), default=None)
        if (got and got[0] == year and prior[1] <= got[1] <= week and stamp and stamp <= now and
            (not last_kick or stamp >= last_kick) and
            valid_proof(proof)):
            out.append(result("weekly_learning", "current" if got == prior else "newer_proof",
                f"Verified published evidence identifies {proof['week_tested']}; expected {expected}.", expected))
        else:
            # Recompute only the prior-week evidence in memory, never publish.
            # Insufficient paired records are a distinct data gap, not proof of
            # a failed publication or evidence that the underlying model lost.
            try:
                eligible = build_evidence(prior_rows(data.get("forecasts"),"rows",prior),
                    prior_rows(data.get("players"),"rows",prior),
                    prior_games, generated_at=now)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                out.append(result("weekly_learning","unavailable_evidence",
                    f"No validated prior-week matched evidence available: {exc}. Existing proof: {proof.get('week_tested') or 'missing'}.",expected))
            else:
                out.append(result("weekly_learning","stale_publication",
                    f"Eligible frozen pairs exist ({eligible['matched_player_game_markets']} player markets, "
                    f"{eligible['completed_games_tested']} games); expected {expected}, "
                    f"published {proof.get('week_tested') or 'missing'}. A green workflow is not proof of publication.",expected))
    # A legacy exact-week proof remains useful. Once a new cycle receipt is
    # present, validate it independently and never infer that a green run
    # produced the proof when its hash or timing does not match.
    if week > 1 and now >= deadline and data.get("weekly_receipt") is not None:
        receipt=obj(data.get("weekly_receipt"))
        proof=obj(data.get("weekly"))
        generated=ts(proof.get("generated_at_utc"))
        completed=ts(receipt.get("completed_at_utc"))
        got=proof_week(proof.get("week_tested"))
        receipt_week=(receipt.get("season"),receipt.get("week"))
        proof_hash=data.get("weekly_sha256")
        if (receipt.get("schema_version")==1 and got==prior and receipt_week==prior and
            valid_proof(proof) and
            isinstance(proof_hash,str) and len(proof_hash)==64 and proof_hash==receipt.get("proof_sha256") and
            generated and receipt.get("proof_generated_at_utc")==proof.get("generated_at_utc") and
            completed and generated<=completed<=now and
            run_id(receipt.get("workflow_run_id")) and run_id(receipt.get("evaluation_run_id"))):
            out.append(result("weekly_cycle_receipt","current","Completion receipt matches published proof bytes, week and timestamp.",expected))
        else:
            out.append(result("weekly_cycle_receipt","stale_publication","Existing cycle receipt does not match current expected proof/week/hash/timing; inspect actual weekly publication.",expected))
    if now < deadline:
        out.append(result("research_desk","pending",f"Current slate research publication due after {deadline.isoformat()}.",target))
    else:
        desk=obj(data.get("desk"))
        stamp=ts(desk.get("generated_at_utc"))
        if (desk.get("season"),desk.get("week")) != key or not stamp or stamp > now or desk.get("status") != "research_only_not_betting_recommendations":
            out.append(result("research_desk","stale_publication",
                f"Published desk is {desk.get('season') or 'missing'}/week {desk.get('week') or 'missing'}; expected {target}.",target))
        elif not rows(desk,"comparisons"):
            out.append(result("research_desk","unavailable_evidence","Current week publication has no player comparisons; no forecasts or DK eligibility inferred.",target))
        else:
            out.append(result("research_desk","current","Current-week research snapshot exists. Missing DK markets are not failures.",target))
    local=now.astimezone(CENTRAL)
    # The normal daily refresh intentionally skips NFL game days. Only check
    # a verified nongame day after all scheduled retry ticks plus grace.
    if local.hour < 19 or any(k.astimezone(CENTRAL).date()==local.date() for _,k in events):
        out.append(result("daily_dk_publication","not_due","Game-day pipeline or daily refresh window still in progress.",target))
    elif local.date() < tuesday:
        out.append(result("daily_dk_publication","not_due","Independent next-slate schedule does not yet cover the current game day.",target))
    else:
        stale=[]
        for label,doc,field in (("game odds",data.get("dk_games"),"snapshot_date_utc"),
                               ("player odds",data.get("dk_players"),"generated_at_utc")):
            stamp=ts(obj(doc).get(field))
            if not stamp or stamp>now or stamp.astimezone(CENTRAL).date()!=local.date() or obj(doc).get("bookmaker")!="draftkings":
                stale.append(label)
        out.append(result("daily_dk_publication","unverified_publication" if stale else "current",
             ("No current-day published timestamp: "+", ".join(stale)+". Provider may have supplied no eligible new quotes; inspect workflow, not a fabricated failure.") if stale else "Published DK snapshot timestamps are current; exact market eligibility checked separately.",target))
    return out

def main():
    docs={}
    for key,name in FILES.items():
        try:
            raw=(DATA/name).read_bytes()
            docs[key]=json.loads(raw)
            if key=="weekly": docs["weekly_sha256"]=hashlib.sha256(raw).hexdigest()
        except (OSError,ValueError):
            docs[key]=None
    report=inspect(docs,datetime.now(timezone.utc))
    print(json.dumps(report,indent=2))
    summary=os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary,"a",encoding="utf-8") as f:
            f.write("\n## Secondary publication checkpoints (read-only)\n")
            for r in report:
                f.write(f"- **{r['check']} · {r['status']}**: {r['detail']}\n")
    for r in report:
        if r["status"] in ("stale_publication","unavailable_evidence","unverified_publication"):
            print(f"::warning::{r['check']} {r['status']}: {r['detail']}")
    # Deliberately no exit failure: the primary watchdog's existing self-heal
    # policy would otherwise repeatedly rerun a persistent secondary gap.
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
