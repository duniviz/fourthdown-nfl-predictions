#!/usr/bin/env python3
"""Research-only, chronological replay of exact official NFL simulation and spread evidence."""
import argparse
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path

WEIGHTS = (0, .25, .5, .65, .75, 1)
SCALES = tuple(.25 + i * .0125 for i in range(301))
def stamp(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
def before(a, b):
    a, b = stamp(a), stamp(b)
    return bool(a and b and a.tzinfo and b.tzinfo and a < b)
def valid_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
def bounded(p):
    return min(1 - 1e-6, max(1e-6, p))
def logit(p):
    p = bounded(p)
    return math.log(p / (1-p))
def logistic(x):
    return 1 / (1 + math.exp(-x))
def loss(p, y):
    p = bounded(p)
    return -math.log(p if y else 1-p)
def metrics(rows):
    if not rows:
        return None
    n = len(rows)
    return {"games": n, "winner_hits": sum((p > .5 and y == 1) or (p < .5 and y == 0) for p, y in rows),
            "no_pick": sum(p == .5 for p, y in rows),
            "brier": round(sum((p-y)**2 for p,y in rows)/n, 6),
            "log_loss": round(sum(loss(p,y) for p,y in rows)/n, 6)}
def get_rows(locks, report):
    actual = defaultdict(list)
    for week in report.get("weeks", []):
        for market in week.get("markets", []):
            if market.get("market") != "game_margin_home":
                continue
            for grade in market.get("details", []):
                if grade.get("evidence_source") == "official_lock" and valid_num(grade.get("actual")):
                    actual[grade["game_id"]].append(grade["actual"])
    by_id = defaultdict(list)
    for row in locks.get("records", []):
        by_id[row.get("game_id")].append(row)
    rows = []
    for game_id, group in by_id.items():
        if len(group) != 1 or len(actual[game_id]) != 1 or actual[game_id][0] == 0:
            continue
        row = group[0]
        kick = row.get("kickoff_utc")
        if row.get("lock_status") != "official" or row.get("source") != "DraftKings":
            continue
        if not all(before(row.get(k), kick) for k in ("forecast_at_utc","captured_at_utc")):
            continue
        sim = row.get("pregame_simulation") or {}
        if sim.get("draws") != 10000 or not before(sim.get("saved_at"), kick) or sim.get("forecast_at") != row.get("forecast_at_utc"):
            continue
        vals = {}
        for model in ("regular","ml"):
            counts = (sim.get("models", {}).get(model) or {}).get("winner") or {}
            h, a, tie = [counts.get(k) for k in ("home","away","push")]
            if any(type(x) is not int or x < 0 for x in (h,a,tie)) or h+a+tie != 10000 or h+a == 0:
                break
            vals[model] = h/(h+a)
        if len(vals)!=2:
            continue
        spread = row.get("dk_home_spread")
        if valid_num(spread) and before(row.get("dk_home_spread_updated_at_utc"),kick) and before(row.get("dk_home_spread_observed_at_utc"),kick):
            vals["market_proxy"] = .5*(1+math.erf(-spread/20))
        rows.append({"game_id":game_id,"season":row["season"],"week":row["week"],"kickoff":kick,
                     "actual":int(actual[game_id][0]>0),**vals})
    return sorted(rows,key=lambda r:(r["season"],r["week"],r["game_id"]))
def review(rows):
    by_week = defaultdict(list)
    for r in rows: by_week[(r["season"],r["week"])].append(r)
    prior = []
    results = []
    for (season,week), group in sorted(by_week.items()):
        if len(prior)>=14:
            item = {"season":season,"week":week,"prior_games":len(prior),"evaluations":{}}
            for model in ("regular","ml"):
                scale = min(SCALES,key=lambda s:sum(loss(logistic(s*logit(r[model])),r["actual"]) for r in prior)+.5*math.log(s)**2)
                raw = [(r[model],r["actual"]) for r in group]
                calibrated = [(logistic(scale*logit(r[model])),r["actual"]) for r in group]
                result = {"temperature_scale":round(scale,4),"raw":metrics(raw),"calibrated":metrics(calibrated)}
                prior_m = [r for r in prior if "market_proxy" in r]
                test_m = [r for r in group if "market_proxy" in r]
                if len(prior_m)>=14 and test_m:
                    w = min(WEIGHTS,key=lambda w:sum(((1-w)*r[model]+w*r["market_proxy"]-r["actual"])**2 for r in prior_m))
                    result["spread_proxy_blend"]={"market_weight":w,"prior_games":len(prior_m),
                        "raw":metrics([(r[model],r["actual"]) for r in test_m]),
                        "market_proxy":metrics([(r["market_proxy"],r["actual"]) for r in test_m]),
                        "blend":metrics([((1-w)*r[model]+w*r["market_proxy"],r["actual"]) for r in test_m])}
                item["evaluations"][model] = result
            results.append(item)
        prior.extend(group)
    return results

def build(locks, report):
    rows = get_rows(locks,report)
    return {"schema":1,"research_only":True,
            "input_grade_published_at":report.get("generated_at_utc"),
            "paired_frozen_decisions":len(rows),"latest_week":([rows[-1]["season"],rows[-1]["week"]] if rows else None),
            "method":"Binary probability conditional on no actual tie. Each test week uses only earlier weeks for fitting; spread proxy is not a moneyline probability. No postgame backfill or production changes.",
            "overall_raw":{m:metrics([(r[m],r["actual"]) for r in rows]) for m in ("regular","ml")},
            "walk_forward":review(rows)}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--locks",default="data/game-official-pregame-locks.json")
    p.add_argument("--grades",default="data/weekly-card-comparison.json")
    p.add_argument("--output",default="lab/data/nfl-win-probability-review.json")
    args=p.parse_args()
    report=build(json.loads(Path(args.locks).read_text()),json.loads(Path(args.grades).read_text()))
    output=Path(args.output);output.parent.mkdir(parents=True,exist_ok=True)
    if not report["paired_frozen_decisions"]:
        raise SystemExit("No verified paired frozen decisions; refusing to overwrite evidence")
    output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    print("Reviewed",report["paired_frozen_decisions"],"verified non-tie games; latest week",report["latest_week"])
if __name__=="__main__":main()
