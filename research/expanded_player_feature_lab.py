"""Standalone, prior-week-only expanded NFL player ML report; no runtime writes.

Run from repo root: python -m research.expanded_player_feature_lab
Requires the same weekly training archive as free_nfl_feature_lab. Outputs
JSON to stdout only. Existing card selection and production files are untouched.
"""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

MARKETS = ("passing_yards", "rushing_yards", "receiving_yards")
DIMS = {"ngs": 4, "snap": 2, "pfr_new": 4, "workload": 4,
        "matchup": 4, "situational": 4, "ftn": 4, "ftn_defense": 4}
CORE = ("ngs", "snap", "pfr_new", "workload", "matchup", "situational")
VARIANTS = {"expanded_core": CORE, "expanded_with_ftn": CORE + ("ftn", "ftn_defense")}
SOURCE = {"passing_yards": "passing", "rushing_yards": "rushing", "receiving_yards": "receiving"}

def num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None

def qb_workload(datasets):
    """QB team attempt share, EPA/attempt, explosive attempt rate, complete rows only."""
    series = defaultdict(list)
    for name, rows in datasets.items():
        if not name.startswith("weekly_"):
            continue
        valid = []
        for r in rows:
            try:
                year, week = int(r["season"]), int(r["week"])
                if not (r.get("game_id") and r.get("player_id") and r.get("team")):
                    continue
                if r.get("season_type", "REG") != "REG" or week < 1:
                    continue
                valid.append((year, week, r))
            except (ValueError, TypeError, KeyError):
                continue
        counts = Counter((r["game_id"], r["player_id"]) for _, _, r in valid)
        # Entire ambiguous team/game denominators are rejected.
        bad = {(r["game_id"], r["team"]) for _, _, r in valid
               if counts[r["game_id"], r["player_id"]] != 1 or num(r.get("attempts")) is None}
        total = defaultdict(float)
        for _, _, r in valid:
            total[r["game_id"], r["team"]] += max(0.0, num(r.get("attempts")) or 0.0)
        for year, week, r in valid:
            k = (r["game_id"], r["team"])
            att, epa, explosive = map(num, (r.get("attempts"), r.get("passing_epa"), r.get("passing_20")))
            if k in bad or att is None or att <= 0 or epa is None or explosive is None or not 0 <= explosive <= att:
                continue
            series[("qb_workload", str(r["player_id"]))].append(((year, week), [att / total[k], epa / att, explosive / att]))
    # Reject ambiguous player/week rows from trade/duplicate source scenarios.
    for k, rows in list(series.items()):
        counts = Counter(w for w, _ in rows)
        series[k] = sorted((w, v) for w, v in rows if counts[w] == 1)
    return series

def complete_lag(series, kind, pid, target, n):
    """All coordinates must be observed in each retained prior-week row."""
    eligible = [(wk, vals) for wk, vals in series.get((kind, str(pid)), [])
                if wk < target and wk[0] >= target[0]-1
                and (wk[0] != target[0] or wk[1] >= target[1]-8)]
    eligible = [vals for _, vals in sorted(eligible)[-4:]
                if len(vals) == n and all(num(v) is not None for v in vals)]
    return ([sum(float(v[i]) for v in eligible)/len(eligible) for i in range(n)] + [1.0]
            if eligible else [0.0]*(n+1))

def enrich(base, series, pfr_ids, qb):
    """Overlay complete source vectors on copied rows, not exported runtime schema."""
    rows = []
    for old in base:
        r = dict(old)
        pid, market, target = str(r["player_id"]), r["market"], tuple(r["key"])
        pfr = pfr_ids.get(pid)
        r["ngs"] = complete_lag(series, SOURCE[market], pid, target, 3)
        r["snap"] = complete_lag(series, "snap", pfr, target, 1)
        r["pfr_new"] = complete_lag(series, "pfr_"+{"passing_yards":"pass","rushing_yards":"rush","receiving_yards":"rec"}[market], pfr, target, 3)
        r["workload"] = (complete_lag(qb, "qb_workload", pid, target, 3) if market == "passing_yards"
                         else complete_lag(series, "workload_"+market, pid, target, 3))
        r["matchup"] = complete_lag(series, "matchup_"+market, r["opponent"], target, 3)
        r["situational"] = complete_lag(series, "situational_"+market, pid, target, 3)
        for group, who in (("ftn", pid), ("ftn_defense",r["opponent"])):
            r[group] = complete_lag(series, group+"_"+market, who, target, 3)
        rows.append(r)
    return rows

def has(row, groups):
    return all(isinstance(row.get(g), list) and len(row[g]) == DIMS[g]
               and all(num(x) is not None for x in row[g]) and row[g][-1] == 1 for g in groups)

def identity(row):
    return (tuple(row["key"]), row["market"], row["player_id"], row.get("team"), row.get("opponent"))

def assess(rows, min_train=100, min_test=30):
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits
    counts = Counter(identity(r) for r in rows)
    rows = [r for r in rows if counts[identity(r)] == 1
            and len(r["base"]) == 8 and all(num(x) is not None for x in (*r["base"], r["actual"], r["baseline"]))
            and r["baseline"] >= 0 and r["actual"] >= 0]
    report = {}
    for market in MARKETS:
        items = [r for r in rows if r["market"] == market]
        keys = sorted({tuple(r["key"]) for r in items})[-12:]
        result = {"rows": len(items), "available_groups": {g: sum(has(r, (g,)) for r in items) for g in DIMS},
                  "variants": {}}
        for name, groups in VARIANTS.items():
            eligible = [r for r in items if has(r, groups)]
            errors = []
            for key in keys:
                train = [r for r in eligible if tuple(r["key"]) < key]
                test = [r for r in eligible if tuple(r["key"]) == key]
                if len(train) < min_train or not test:
                    continue
                def vector(r, richer):
                    return r["base"] + ([v for g in groups for v in r[g]] if richer else [])
                with threadpool_limits(limits=2):
                    forecasts=[]
                    for richer in (False, True):
                        model = make_pipeline(StandardScaler(), Ridge(alpha=100))
                        model.fit([vector(r,richer) for r in train],[r["actual"] for r in train])
                        forecasts.append(model.predict([vector(r,richer) for r in test]))
                for r, base, candidate in zip(test,*forecasts):
                    clamp=lambda p: min(1.25*r["baseline"], max(.75*r["baseline"], float(p)))
                    errors.append((key, abs(clamp(base)-r["actual"]), abs(clamp(candidate)-r["actual"])))
            def score(points):
                if not points: return None
                return {"rows": len(points), "weeks": len({k for k,_,_ in points}),
                        "baseline_mae": sum(b for _,b,_ in points)/len(points),
                        "expanded_mae": sum(c for _,_,c in points)/len(points)}
            result["variants"][name] = {"groups": list(groups), "complete_rows": len(eligible),
                "status": "evaluated" if len(errors)>=min_test else "insufficient_matched_rows",
                "selection": score([r for r in errors if r[0] in keys[:-4]]),
                "confirmation": score([r for r in errors if r[0] in keys[-4:]])}
        report[market]=result
    return {"research_only": True, "production_changed": False, "automatic_promotion": False,
            "markets": report, "limitations": ["Complete, strictly prior-week source groups only; compare identical rows and weeks.",
            "Historical weekly sources may contain later corrections; no timestamp-safe current injury/depth, routes or weather history.",
            "Baseline uses existing ML score inputs, not the selected live ML card. No verified DK outcome replay. No activation."]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,default=Path("data/weekly-player-ml-training.csv"))
    p.add_argument("--start",type=int,default=2018)
    p.add_argument("--end",type=int,default=datetime.now(timezone.utc).year)
    p.add_argument("--fixture",type=Path,help="Offline enriched JSON rows, for tests only")
    args=p.parse_args()
    if args.fixture:
        rows=json.loads(args.fixture.read_text())
    else:
        if args.start < 2016 or args.end < args.start or args.end > datetime.now(timezone.utc).year:
            p.error("invalid season interval")
        import nflreadpy as nfl
        from research.free_nfl_feature_lab import load_sources, assemble_index, enriched_rows
        with args.input.open(newline="",encoding="utf-8-sig") as f: raw=list(csv.DictReader(f))
        datasets=load_sources(nfl,list(range(args.start,args.end+1)))
        series,pfr,_=assemble_index(datasets)
        rows=enrich(enriched_rows(raw,series,pfr),series,pfr,qb_workload(datasets))
    print(json.dumps(assess(rows),indent=2))

if __name__=="__main__":
    main()
