"""Capture verified NFL pregame simulation inputs and actual counts at the lock."""
import json
import math
import subprocess
from datetime import timedelta

from college.simulation_receipts import DRAWS, exact_counts
from live.game_pregame_observations import dt

NODE = """const fs=require('fs');
const {build}=require('./assets/fd-nfl-simulation.js');
const x=JSON.parse(fs.readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(build(x)?.simulation?.models?.ml||{}));"""


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def selected(lock, forecast, kickoff, cutoff):
    names = ("game_margin_home", "game_total")
    models = {}
    for name in names:
        e = lock.get("game_ml_card_evidence", {}).get(name, {})
        choice = (e.get("selected") or {}).get("model")
        value = (e.get("predictions") or {}).get(choice) if isinstance(choice,str) else None
        generated,published=dt(e.get("generated_at_utc")),dt(e.get("published_at_utc"))
        if (not number(value) or not generated or not published or
                not forecast <= generated <= published <= cutoff or e.get("game_id") != lock["game_id"]
                or e.get("player_id") != "GAME" or e.get("market") != name
                or dt(e.get("source_forecast_at_utc")) != forecast or dt(e.get("kickoff_utc")) != kickoff
                or not e.get("source_commit")):
            return {}
        models[name] = {"candidate":value, "model":choice, "source_commit":e["source_commit"]}
    return models


def receipt(lock, feed, now, ml_builder=None):
    start, forecast, capture, sim_at = (dt(x) for x in (lock.get("kickoff_utc"),
        lock.get("forecast_at_utc"), lock.get("captured_at_utc"), feed.get("generated_at_utc")))
    if (lock.get("lock_status") not in {"official","last_available"} or not all((start,forecast,capture,sim_at))
            or not forecast <= sim_at <= now < start or capture > now or capture < forecast
            or dt(feed.get("forecast_generated_at_utc")) != forecast):
        return None
    found=[r for r in feed.get("games", []) if r.get("game_id")==lock.get("game_id")]
    points=[lock.get("projected_home_score"),lock.get("projected_away_score")]
    if len(found)!=1 or not all(number(x) for x in points):
        return None
    r=found[0]
    if (dt(r.get("kickoff_utc"))!=start or r.get("simulations")!=DRAWS or r.get("forecast_points")!=points
            or any(r.get(side)!=lock.get(side) for side in ("home","away"))):
        return None
    raw=r.get("raw_counts", {})
    winner=exact_counts(raw.get("winner"),"winner")
    if not winner:
        return None
    matched={}
    line={}
    regular={"winner":winner}
    for market, field in (("spread","home_spread"),("total","total")):
        value=lock.get("dk_"+field)
        quoted=dt(lock.get("dk_"+field+"_updated_at_utc"))
        seen=dt(lock.get("dk_"+field+"_observed_at_utc"))
        if (number(value) and value==r.get("dk_"+field)
                and lock.get("source")=="DraftKings"
                and dt(r.get("dk_quote_kickoff_utc"))==start
                and quoted and seen and quoted<=seen<=capture and seen<=sim_at
                and seen-quoted<=timedelta(hours=2)
                and dt(r.get(field+"_verified_at_utc"))==quoted
                and dt(r.get(field+"_observed_at_utc"))==seen):
            counts=exact_counts(raw.get(market),market)
            if counts:
                regular[market]=counts
                line[field]=value
                matched[market]={"value":value,"quoted":quoted.isoformat(),"observed":seen.isoformat()}
    result={"draws":DRAWS,"method":"nfl-matchup-panel-v1","forecast_at":forecast.isoformat(),
            "regular_simulated_at":sim_at.isoformat(),"saved_at":now.isoformat(),
            "quotes":matched,"models":{"regular":regular}}
    candidates=selected(lock,forecast,start,capture)
    if candidates:
        inputs={"projection":{k:lock[k] for k in ("game_id","kickoff_utc")},
                "game":{"date":lock["kickoff_utc"], **{k:{"abbr":lock[k]} for k in ("home","away")}},
                "row":r,"simulationAt":sim_at.isoformat(),"forecastAt":forecast.isoformat(),
                "line":line,"candidates":candidates,"now":int(now.timestamp()*1000)}
        try:
            ml=(ml_builder or build_ml)(inputs)
            ml={k:counts for k in regular if (counts:=exact_counts(ml.get(k),k)) is not None}
            if ml:
                result["models"]["ml"]=ml
                result["ml_inputs"]=candidates
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f"NFL ML simulation receipt skipped: {type(exc).__name__}")
    return result


def build_ml(args):
    r=subprocess.run(["node","-e",NODE],input=json.dumps(args),text=True,
                     capture_output=True,timeout=4,check=True)
    return json.loads(r.stdout)


def preserve(records, old, feed, clock):
    existing={r.get("game_id"):r for r in old if isinstance(r,dict)}
    for lock in records:
        prior=existing.get(lock.get("game_id"),{})
        # Never backfill an existing final lock; early checkpoints can become official.
        if "pregame_simulation" in lock or (prior.get("lock_status") in {"official","last_available","forecast_only"}
                and prior.get("kickoff_utc")==lock.get("kickoff_utc")):
            continue
        snapshot=receipt(lock,feed,clock())
        completed=clock()
        if snapshot and completed < dt(lock.get("kickoff_utc")):
            snapshot["saved_at"]=completed.isoformat()
            lock["pregame_simulation"]=snapshot
