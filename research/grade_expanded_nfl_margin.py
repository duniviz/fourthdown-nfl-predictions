"""Grade immutable expanded NFL margin snapshots, never reconstruct forecasts.

CLI: python -m research.grade_expanded_nfl_margin --artifact FILE --archived-at UTC
      [--artifact FILE2 --archived-at UTC2] --locks LOCKS --results RESULTS
Caller must supply the actual trusted archive/commit publication timestamp for
each file; a self-reported generation time alone does not establish provenance.
No writes, no promotion; official locks only.
"""
import argparse
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

MODEL = "research_efficiency_ridge_v1"
MARKET = "game_margin_home"

def stamp(value):
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo is not None else None
    except (ValueError, TypeError):
        return None

def num(v):
    try:
        if isinstance(v, bool): return None
        v = float(v)
        return v if math.isfinite(v) else None
    except (ValueError, TypeError):
        return None

def sha(v):
    return isinstance(v, str) and re.fullmatch(r"[a-f0-9]{40}", v) is not None

def key(r):
    return r.get("game_id")

def identity(r):
    return key(r), r.get("home"), r.get("away"), stamp(r.get("kickoff_utc"))

def unique(rows):
    out, bad = {}, set()
    for r in rows:
        k = key(r)
        if not k: continue
        if k in out and out[k] != r: bad.add(k)
        out[k] = r
    return {k:v for k,v in out.items() if k not in bad}, bad

def official(lock):
    kick, cutoff, capture, forecast, updated, observed = (
        stamp(lock.get(k)) for k in ("kickoff_utc","lock_cutoff_utc","captured_at_utc",
        "forecast_at_utc","dk_home_spread_updated_at_utc","dk_home_spread_observed_at_utc"))
    return (lock.get("lock_status") == "official" and lock.get("source") == "DraftKings"
            and all((kick,cutoff,capture,forecast,updated,observed))
            and forecast <= cutoff < kick and forecast <= capture < kick
            and updated <= observed <= min(cutoff,capture)
            and num(lock.get("dk_home_spread")) is not None and num(lock.get("projected_margin_home")) is not None)

def final_matches(lock, result, reported_at):
    if not result or identity(lock) != identity(result): return False
    if (result.get("season"),result.get("week")) != (lock.get("season"),lock.get("week")): return False
    if result.get("lock_status") != "official": return False
    for k in ("lock_cutoff_utc","forecast_at_utc","dk_at_utc"):
        if stamp(lock.get(k)) is None or stamp(lock.get(k)) != stamp(result.get(k)): return False
    for k in ("dk_home_spread","projected_margin_home"):
        if num(lock.get(k)) != num(result.get(k)): return False
    a,b = num(result.get("home_score")), num(result.get("away_score"))
    return (a is not None and b is not None and a>=0 and b>=0 and a.is_integer() and b.is_integer()
            and reported_at is not None and reported_at > stamp(lock["kickoff_utc"]))

def ml_evidence(lock):
    b = (lock.get("game_ml_card_evidence") or {}).get(MARKET) or {}
    if b.get("game_id") != key(lock) or b.get("player_id") != "GAME" or b.get("market") != MARKET:
        return None
    kick = stamp(lock.get("kickoff_utc"))
    forecast = stamp(lock.get("forecast_at_utc"))
    limit = min(stamp(lock["captured_at_utc"]),stamp(lock["lock_cutoff_utc"]))
    gen,pub = stamp(b.get("generated_at_utc")),stamp(b.get("published_at_utc"))
    if (stamp(b.get("kickoff_utc")) != kick or stamp(b.get("source_forecast_at_utc")) != forecast
            or not sha(b.get("source_commit")) or not gen or not pub or not forecast <= gen <= pub <= limit):
        return None
    selected = b.get("selected") or {}
    model = selected.get("model")
    # After the user's explicit selection, continue measuring the prior
    # weekly ML challenger rather than comparing the expanded margin to itself.
    if model == MODEL:
        from research.select_expanded_margin import valid_selection
        if not valid_selection(b): return None
        selected = b.get("prior_selected") or {}
        model = selected.get("model", "current")
    predictions = b.get("predictions") or {}
    current = num(predictions.get("current"))
    shadow = num(((lock.get("game_ml_shadow") or {}).get("markets") or {}).get(MARKET,{}).get("candidate"))
    if current is None or shadow is None or abs(current-shadow)>.11: return None
    if model not in {"current","ridge","random_forest","gradient_boosting","xgboost"}: return None
    if model != "current" and (not isinstance(selected.get("samples"),int) or selected["samples"]<4): return None
    m = num(predictions.get(model))
    return (m,model) if m is not None else None

def snapshots(artifacts):
    out, issues = defaultdict(list), Counter()
    target = set()
    for doc, archive_at in artifacts:
        archived = stamp(archive_at)
        gen, source = stamp(doc.get("generated_at_utc")), stamp(doc.get("source_forecast_at_utc"))
        season,week = doc.get("target_season"),doc.get("target_week")
        if type(season) is not int or type(week) is not int: issues["invalid_artifact"]+=1; continue
        target.add((season,week))
        if (doc.get("schema_version") != 1 or doc.get("status") != "verified_future_slate"
                or doc.get("model") != MODEL or doc.get("minimum_lead_minutes") != 30
                or not sha(doc.get("source_commit")) or not all((archived,gen,source)) or not source<=gen<=archived):
            issues["invalid_artifact"]+=1; continue
        game_rows, duplicated = unique(doc.get("games") or [])
        issues["conflicting_preview_game"]+=len(duplicated)
        for gid,r in game_rows.items():
            kick=stamp(r.get("kickoff_utc")); ft=stamp(r.get("forecast_at_utc")); value=num(r.get("projected_margin_home"))
            if (not kick or not ft or not source<=ft<=gen<=archived<=kick-timedelta(minutes=30)
                or value is None or not r.get("home") or not r.get("away") or r["home"]==r["away"]
                or not gid.startswith(f"{season}_{week:02d}_") or num(r.get("training_rows")) is None
                or num(r["training_rows"])<=0 or r.get("pbp_prior_coverage") is None):
                issues["invalid_or_late_preview"]+=1; continue
            out[gid].append((archived,gen,ft,value,r,doc["source_commit"]))
    return out,target,issues

def latest(rows,lock):
    limit=min(stamp(lock["captured_at_utc"]),stamp(lock["lock_cutoff_utc"]))
    eligible=[r for r in rows if r[0]<=limit and identity(r[4])==identity(lock)]
    if not eligible:return None,"no_matching_pregame_preview"
    # Rank by actual forecast generation, then archive time; conflicting same
    # generation claims are not resolved by later copies.
    best_gen=max(r[1] for r in eligible)
    newest=[r for r in eligible if r[1]==best_gen]
    claims={(r[2],r[3],r[5],json.dumps(r[4],sort_keys=True)) for r in newest}
    if len(claims)!=1:return None,"conflicting_latest_preview"
    return max(newest,key=lambda r:r[0]),None

def sign(v):
    return 1 if v>1e-9 else -1 if v< -1e-9 else 0

def summarize(rows, models):
    result={"matched_rows":len(rows),"mae":{},"winner":{},"ats":{}}
    for name in models:
        result["mae"][name]=(sum(abs(r[name]-r["actual"]) for r in rows)/len(rows) if rows else None)
    for market,offset in (("winner",lambda r:0),("ats",lambda r:r["dk_home_spread"])):
        counts=Counter()
        hits=Counter()
        for r in rows:
            outcome=sign(r["actual"]+offset(r))
            if not outcome:
                counts["tie_or_push"]+=1; continue
            predictions={m:sign(r[m]+offset(r)) for m in models}
            if 0 in predictions.values():
                counts["no_pick"]+=1; continue
            counts["samples"]+=1
            for m,p in predictions.items():hits[m]+=p==outcome
        result[market]={**{k:counts[k] for k in ("samples","tie_or_push","no_pick")},
                        "models":{m:{"hits":hits[m],"misses":counts["samples"]-hits[m]} for m in models}}
    return result

def grade(artifacts, lock_doc, result_doc):
    previews,targets,issues=snapshots(artifacts)
    locks,lock_dup=unique(lock_doc.get("records") or [])
    finals,final_dup=unique(result_doc.get("rows") or [])
    reported_at=stamp(result_doc.get("generated_at_utc"))
    issues["conflicting_lock_records"]=len(lock_dup)
    issues["conflicting_final_records"]=len(final_dup)
    if result_doc.get("source")!="timestamped pregame game forecast locks": reported_at=None
    eligible={k:r for k,r in locks.items() if (r.get("season"),r.get("week")) in targets}
    rows=[]
    for gid,lock in sorted(eligible.items()):
        if not official(lock):
            issues["unverified_official_lock_or_spread"]+=1; continue
        if not final_matches(lock,finals.get(gid),reported_at):
            issues["missing_or_mismatched_final"]+=1;continue
        candidate,why=latest(previews.get(gid,[]),lock)
        if not candidate:issues[why]+=1;continue
        fin=finals[gid]
        row={"game_id":gid,"forecast_at_utc":candidate[2].isoformat(),"archived_at_utc":candidate[0].isoformat(),
             "source_commit":candidate[5],"actual":num(fin["home_score"])-num(fin["away_score"]),
             "dk_home_spread":num(lock["dk_home_spread"]),"regular":num(lock["projected_margin_home"]),"expanded":candidate[3]}
        ml=ml_evidence(lock)
        if ml:row["ml"],row["ml_model"]=ml
        else:issues["selected_ml_missing_or_unverified"]+=1
        rows.append(row)
    issues["preview_games_without_lock"]=len(set(previews)-set(eligible))
    trio=[r for r in rows if "ml" in r]
    duo=[r for r in rows if "ml" not in r]
    return {"research_only":True,"automatic_promotion":False,"target_weeks":sorted(targets),
            "coverage":{"target_lock_rows":len(eligible),"qualifying_preview_games":len(previews),
                        "missing_or_excluded":dict(issues)},
            "three_way_same_rows":summarize(trio,("regular","ml","expanded")),
            "separate_report_only_ml_unavailable":summarize(duo,("regular","expanded")),
            "rows":rows}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--artifact",type=Path,action="append",required=True)
    p.add_argument("--archived-at",action="append",required=True)
    p.add_argument("--locks",type=Path,default=Path("data/game-official-pregame-locks.json"))
    p.add_argument("--results",type=Path,default=Path("data/game-official-results.json"))
    a=p.parse_args()
    if len(a.artifact)!=len(a.archived_at):p.error("provide one actual archived timestamp per file")
    read=lambda path:json.loads(path.read_text())
    print(json.dumps(grade([(read(path),at) for path,at in zip(a.artifact,a.archived_at)],read(a.locks),read(a.results)),indent=2))
if __name__=="__main__":main()
