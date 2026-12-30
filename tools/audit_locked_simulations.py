"""Research replay of FourthDown simulations on verified frozen pregame inputs.

Does not fit a calibrator, read display-only odds, or edit published feeds.
"""
import argparse
import json
import math
import subprocess
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

from college import market_trial as trial
from college import simulate as college_sim
from live.simulate import simulate_games

MARKETS = ("winner", "spread", "total")
MODELS = ("regular", "ml")
SIDES = {"winner": ("home", "away", "push"), "spread": ("home", "away", "push"),
         "total": ("over", "under", "push")}
PATHS = {"FBS": "college-football", "NCAAM": "college-basketball"}
NFL_ALIASES = {"LA": "LAR", "WSH": "WAS", "JAC": "JAX"}
NODE = """
const build=require('./assets/fd-nfl-simulation.js').build;
const input=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(input.map(x=>build(x)?.simulation.models ?? {})));
"""


def read(path):
    return json.loads(Path(path).read_text())


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def finite_pair(values):
    return isinstance(values, (list, tuple)) and len(values) == 2 and all(map(numeric, values))


def outcome(market, line, final):
    h, a = final
    d = h - a if market == "winner" else (h - a + line if market == "spread" else h + a - line)
    return SIDES[market][0 if d > 0 else 1 if d < 0 else 2]


def college_receipt(market, lock, kickoff):
    quote = lock.get("quote", {})
    obs, stamped, captured = (trial.timestamp(v) for v in
                              (quote.get("observed"), quote.get("quoted"), lock.get("captured")))
    values = quote.get("values", ())
    needed = 2 if market == "winner" else 1
    return (quote.get("event_id") and all((obs, stamped, captured)) and
            obs - trial.MAX_QUOTE_AGE <= stamped <= obs <= captured and
            trial.LOCK_END <= kickoff - obs <= trial.LOCK_START and
            trial.LOCK_END <= kickoff - captured <= trial.LOCK_START and
            isinstance(values, list) and len(values) == needed and all(map(numeric, values)) and
            (market != "winner" or all(abs(v) >= 100 for v in values)) and
            (market != "total" or values[0] > 0))


def college_samples(sport, records, calibration):
    for gid, record in records.items():
        kickoff = trial.timestamp(record.get("kickoff"))
        teams, final = record.get("teams", ()), record.get("final")
        if (not kickoff or not finite_pair(final) or min(final) < 0 or final[0] == final[1]
                or not isinstance(teams, list) or len(teams) != 2
                or not all(isinstance(v, str) and v for v in teams) or teams[0] == teams[1]):
            continue
        for market, lock in record.get("markets", {}).items():
            if market not in MARKETS or not college_receipt(market, lock, kickoff):
                continue
            models = lock.get("models", {})
            if not all(finite_pair(models.get(m)) and models[m][1] > 0 and
                       abs(models[m][0]) <= models[m][1] for m in MODELS):
                continue
            line = lock["quote"]["values"][0] if market != "winner" else None
            fields = {"moneyline": {"home_moneyline": lock["quote"]["values"][0]},
                      "spread": {"home_spread": line}, "total": {"total": line}}
            row = {"id": gid, "kickoff": record["kickoff"],
                   "lines": fields["moneyline" if market == "winner" else market]}
            row.update({m: dict(zip(("home_margin", "total"), models[m])) for m in MODELS})
            simulated = college_sim.simulate(row, calibration, sport)["models"]
            for model in MODELS:
                yield model, market, simulated[model][market], outcome(market, line, final)


def same_team(a, b):
    return a and b and NFL_ALIASES.get(a, a) == NFL_ALIASES.get(b, b)


def nfl_input(lock, result):
    ts = trial.timestamp
    kickoff, forecast, captured = [ts(lock.get(k)) for k in
                                    ("kickoff_utc", "forecast_at_utc", "captured_at_utc")]
    final = [result.get("home_score"), result.get("away_score")]
    if (lock.get("lock_status") != "official" or not all((kickoff, forecast, captured))
            or not forecast <= captured < kickoff or ts(result.get("kickoff_utc")) != kickoff
            or not all(same_team(lock.get(s), result.get(s)) for s in ("home", "away"))
            or not finite_pair(final) or min(final) < 0 or result["game_id"] != lock["game_id"]):
        return None
    points = [lock.get("projected_home_score"), lock.get("projected_away_score")]
    if not finite_pair(points) or min(points) < 0:
        return None
    quote, line = {}, {}
    for field, key in (("home_spread", "home_spread"), ("total", "total")):
        v = lock.get("dk_" + field)
        quote_at = ts(lock.get("dk_" + field + "_updated_at_utc"))
        observed = ts(lock.get("dk_" + field + "_observed_at_utc"))
        if (numeric(v) and v == result.get("dk_" + field) and lock.get("source") == "DraftKings"
                and quote_at and observed and quote_at <= observed <= captured
                and observed - quote_at <= timedelta(hours=2)):
            quote[key] = line[key] = v
    candidates = {}
    for key in ("game_margin_home", "game_total"):
        ev = (lock.get("game_ml_card_evidence") or {}).get(key, {})
        model = (ev.get("selected") or {}).get("model")
        v = (ev.get("predictions") or {}).get(model)
        created = ts(ev.get("generated_at_utc"))
        seen = ts(ev.get("published_at_utc"))
        if (numeric(v) and created and seen and forecast <= created <= seen <= captured
                and ts(ev.get("source_forecast_at_utc")) == forecast
                and ev.get("game_id") == lock["game_id"] and ev.get("market") == key
                and ts(ev.get("kickoff_utc")) == kickoff and ev.get("source_commit")):
            candidates[key] = {"candidate": v}
            if model=="combined_total_v1":
                from research.select_combined_total import valid_selection
                if not valid_selection(ev):
                    candidates.pop(key,None);continue
                candidates[key]["base_total"]=ev["combined_total_source"]["raw_value"]
    g = {**lock, "projected_home_score": points[0], "projected_away_score": points[1]}
    odds = [{**quote,"bookmaker": "draftkings", "home":g["home"], "away":g["away"],
             "commence_time":g["kickoff_utc"]}] if quote else []
    row = simulate_games([g], odds)[0]
    return {"projection": {k: g[k] for k in ("game_id","kickoff_utc")},
            "game": {"date":g["kickoff_utc"], **{k:{"abbr":g[k]} for k in ("home","away")}},
            "row":row,"simulationAt":g["captured_at_utc"],"forecastAt":g["forecast_at_utc"],
            "now":int(captured.timestamp()*1000)+1,"line":line,"candidates":candidates}, final


def nfl_samples(locks, results):
    finals = {row["game_id"]: row for row in results}
    prepared = [x for lock in locks if lock["game_id"] in finals
                if (x := nfl_input(lock, finals[lock["game_id"]])) is not None]
    if not prepared:
        return
    args, scores = zip(*prepared)
    result = subprocess.run(["node", "-e", NODE], input=json.dumps(args), text=True,
                            capture_output=True, check=True)
    for expected, final, models in zip(args, scores, json.loads(result.stdout), strict=True):
        for model, simulated in models.items():
            for market in MARKETS:
                if market in simulated:
                    line = expected["line"].get("home_spread" if market == "spread" else "total")
                    yield model, market, simulated[market], outcome(market, line, final)


def summarize(samples):
    rows = defaultdict(list)
    for model, market, counts, actual in samples:
        sides = SIDES[market]
        draws = sum(counts.values())
        p = {s: counts[s]/draws for s in sides}
        chosen = max(sides[:2], key=p.get)
        rows[model, market].append((p, actual, chosen))
    report = {}
    for m in MODELS:
        report[m] = {}
        for market in MARKETS:
            items = rows[m, market]
            report[m][market] = {"n": len(items)}
            if not items:
                continue
            buckets = []
            for lo, hi in ((.0,.6),(.6,.7),(.7,.8),(.8,1.01)):
                group = [(p[s], s == act) for p, act, s in items if lo <= p[s] < hi]
                if group:
                    buckets.append({"band": [lo, min(1, hi)],"n": len(group),
                                    "mean_predicted": round(sum(p for p,_ in group)/len(group),4),
                                    "actual_hits":sum(ok for _,ok in group)})
            report[m][market].update({
                "pushes":sum(act == "push" for _,act,_ in items),
                "brier_3way":round(sum(sum((q-(s==act))**2 for s,q in p.items())
                                       for p,act,_ in items)/len(items),4),
                "buckets": buckets})
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--fbs-season", type=int, default=2026)
    p.add_argument("--ncaam-season", type=int, default=2027)
    x = p.parse_args()
    cal = college_sim.read_calibration()
    seasons = {"FBS":x.fbs_season, "NCAAM":x.ncaam_season}
    r = {}
    for sport, path in PATHS.items():
        season = seasons[sport]
        if season <= cal[sport]["error_season"]:
            p.error(f"{sport} season must be later than the error-pool season")
        archive_path = Path("research/ncaa/live") / path / f"{season}.json"
        r[sport] = summarize(college_samples(sport, read(archive_path)["records"], cal[sport]))
    r["NFL"] = summarize(nfl_samples(read("data/game-official-pregame-locks.json")["records"],
                                     read("data/game-official-results.json")["rows"]))
    x.output.write_text(json.dumps({"replay_only":True,"production_changed":False,
        "limitations":["Probabilities are deterministic replays on frozen inputs, not receipts of what was displayed.",
                       "College residual tables are the current versions, not historical snapshots.",
                       "Three-way scores include push probability; samples need not match across models.",
                       "Confidence bins are descriptive only. No calibration change was fit or promoted."],
        "college_seasons":seasons,"sports": r},indent=2)+"\n")


if __name__ == "__main__":
    main()
