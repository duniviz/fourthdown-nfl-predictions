"""Weekly direct NCAAM winner and totals learner on verified pregame records.

Forecast points/score simulations are unchanged. A learned side is separate from
the score-derived lean, and only exists for an exact verified current quote.
"""
import hashlib
import json
import math
from datetime import timedelta
from zoneinfo import ZoneInfo

from college import market_trial as trial

MARKETS = ("winner", "total")
VERSION = "ncaam-weekly-market-logit-v1"
MIN_TRAIN = 100
FINAL_GUARD = timedelta(hours=8)


def week_start(now):
    """Monday noon Central, after the preceding week's late Sunday games."""
    local = now.astimezone(ZoneInfo("America/Chicago"))
    start = (local - timedelta(days=local.weekday())).replace(hour=12, minute=0, second=0, microsecond=0)
    return start if local >= start else start - timedelta(days=7)


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def valid_quote(quote, market, before):
    if not isinstance(quote, dict) or not quote.get("event_id"):
        return False
    seen, updated = trial.timestamp(quote.get("observed")), trial.timestamp(quote.get("quoted"))
    values = quote.get("values")
    if not seen or not updated or not seen - trial.MAX_QUOTE_AGE <= updated <= seen <= before:
        return False
    if not isinstance(values, list) or len(values) != (2 if market == "winner" else 1) or not all(map(finite, values)):
        return False
    return (all(abs(v) >= 100 for v in values) if market == "winner" else
            values[0] > 0 if market == "total" else True)


def earlier_quote(early, quote, market, at):
    early_market = "spread" if market == "winner" else market
    if not valid_quote(early, early_market, at) or early["event_id"] != quote["event_id"]:
        return False
    return (timedelta(minutes=30) <= trial.timestamp(quote["observed"]) - trial.timestamp(early["observed"]) <= timedelta(days=7)
            and trial.timestamp(early["quoted"]) <= trial.timestamp(quote["quoted"]))


def feature_vector(market, regular, ml, quote, early, spread=None):
    """Features exactly match the chronological context logistic replay."""
    line = quote["values"][0] if market == "total" else 0
    earlier = early["values"][0] * (1 if market == "total" else -1)
    current_spread = abs(spread["values"][0]) if market == "total" and spread else 0
    values = [regular-line, ml-line, earlier-line, abs(regular-ml),
              abs(ml-line), abs(regular-line), line, current_spread]
    if market == "winner":
        p, q = (trial.price_prob(v) for v in quote["values"])
        values.append(math.log(p/q))
    return values


def training_rows(records, market, cutoff):
    rows = []
    for game_id, record in sorted(records.items()):
        tip = trial.timestamp(record.get("kickoff"))
        lock = record.get("markets", {}).get(market)
        final = record.get("final")
        if not tip or tip + FINAL_GUARD > cutoff or not lock or not isinstance(final, list) or len(final) != 2 or not all(map(finite, final)):
            continue
        teams = record.get("teams")
        if not isinstance(teams, list) or len(teams) != 2 or not all(teams) or teams[0] == teams[1]:
            continue
        at, quote = trial.timestamp(lock.get("captured")), lock.get("quote")
        if not at or not tip-trial.LOCK_START <= at <= tip-trial.LOCK_END or not valid_quote(quote, market, at):
            continue
        early = lock.get("earlier_spread_quote") if market == "winner" else lock.get("input")
        if not earlier_quote(early, quote, market, at):
            continue
        models = lock.get("models", {})
        ix = int(market == "total")
        if any(not isinstance(models.get(name), list) or len(models[name]) != 2 or not all(map(finite, models[name])) for name in ("regular", "ml")):
            continue
        spread = None
        s = record.get("markets", {}).get("spread", {})
        st = trial.timestamp(s.get("captured"))
        if market == "total" and st and st <= at and valid_quote(s.get("quote"), "spread", st) and s["quote"]["event_id"] == quote["event_id"]:
            spread = s["quote"]
        line = quote["values"][0] if market == "total" else 0
        actual = sum(final) if market == "total" else final[0]-final[1]
        if actual == line:
            continue  # pushes cannot teach over vs under
        rows.append((game_id, feature_vector(market, models["regular"][ix], models["ml"][ix], quote, early, spread), int(actual > line)))
    return rows


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def usable_model(model, market):
    dims = 9 if market == "winner" else 8
    if not isinstance(model, dict) or not isinstance(model.get("games"), int) or model["games"] < MIN_TRAIN:
        return False
    if not finite(model.get("intercept")):
        return False
    for key in ("mean", "scale", "coef"):
        v = model.get(key)
        if not isinstance(v, list) or len(v) != dims or not all(map(finite, v)):
            return False
    return all(v > 0 for v in model["scale"])


def prepare(records, previous, now, season):
    """Freeze a policy once per completed week; no network or odds calls."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    cutoff = week_start(now)
    stamp = cutoff.isoformat()
    if (isinstance(previous, dict) and previous.get("version") == VERSION and
            previous.get("week") == stamp and previous.get("season") == season and
            previous.get("digest") == digest({k: v for k, v in previous.items() if k != "digest"}) and
            all(usable_model(m, key) for key, m in previous.get("models", {}).items() if key in MARKETS)):
        return previous
    policies = {}
    for market in MARKETS:
        rows = training_rows(records, market, cutoff)
        if len(rows) < MIN_TRAIN or len({r[2] for r in rows}) < 2:
            continue
        x, y = [r[1] for r in rows], [r[2] for r in rows]
        scaler = StandardScaler().fit(x)
        fit = LogisticRegression(C=.10, max_iter=1000).fit(scaler.transform(x), y)
        policies[market] = {"games":len(rows), "input_sha256":digest(rows), "mean":scaler.mean_.tolist(),
                            "scale":scaler.scale_.tolist(), "coef":fit.coef_[0].tolist(), "intercept":float(fit.intercept_[0])}
    body = {"version":VERSION, "week":stamp, "season":season, "models":policies}
    return {**body,"digest":digest(body)}


def estimate(model, values):
    logit = model["intercept"] + sum(c*(v-m)/s for c,v,m,s in zip(model["coef"],values,model["mean"],model["scale"],strict=True))
    return 1/(1+math.exp(-max(-40,min(40,logit))))


def recommend(row, record, game, policy, now):
    if not policy or not record or game.scores is not None or now >= game.date:
        return {}
    if record.get("kickoff") != game.date.isoformat() or record.get("teams") != [game.home_id, game.away_id]:
        return {}
    result = {}
    for market in MARKETS:
        model = policy.get("models", {}).get(market)
        if not usable_model(model, market):
            continue
        quote = trial.snapshot(row.get("lines", {}), market, game.date, now)
        if not quote:
            continue
        lock = record.get("markets", {}).get(market)
        if lock:
            old = lock.get("learned_ml")
            if old and valid_receipt(old, market, quote, lock.get("earlier_spread_quote") if market=="winner" else lock.get("input"), now):
                result[market] = old
            continue  # historical lock must never be modified
        early = record.get("early", {}).get("spread" if market == "winner" else market)
        if not earlier_quote(early, quote, market, now):
            continue
        spread = trial.snapshot(row["lines"], "spread", game.date, now) if market == "total" else None
        index = "total" if market == "total" else "home_margin"
        reg, ml = row["regular"][index], row["ml"][index]
        if not finite(reg) or not finite(ml):
            continue
        p = estimate(model, feature_vector(market, reg, ml, quote, early, spread))
        if abs(p-.5) < 1e-10:
            continue
        pick = (("over" if p>.5 else "under") if market=="total" else ("home" if p>.5 else "away"))
        result[market] = {"market":market, "pick":pick, "probability":round(max(p,1-p),6),
                          "quote":quote,"earlier_quote":early,"week":policy["week"],"policy_digest":policy["digest"],
                          "training_games":model["games"],"forecast_at":now.isoformat()}
    return result


def valid_receipt(receipt, market, quote, early, captured):
    if not isinstance(receipt, dict) or receipt.get("market") != market or receipt.get("quote") != quote or receipt.get("earlier_quote") != early:
        return False
    forecast = trial.timestamp(receipt.get("forecast_at"))
    week = trial.timestamp(receipt.get("week"))
    p = receipt.get("probability")
    return (receipt.get("pick") in (("home","away") if market=="winner" else ("over","under")) and finite(p) and .5<=p<=1
            and captured is not None and forecast is not None and week is not None and week <= forecast <= captured
            and isinstance(receipt.get("training_games"),int) and receipt["training_games"] >= MIN_TRAIN
            and isinstance(receipt.get("policy_digest"),str) and len(receipt["policy_digest"]) == 64)


def summarize(records, week=None):
    report = {}
    for market in MARKETS:
        counts = {k:0 for k in ("saved","pending","hit","miss","push","baseline_hit","baseline_miss","baseline_no_pick")}
        for r in records.values():
            lock = r.get("markets",{}).get(market, {})
            rec = lock.get("learned_ml")
            if not rec or not valid_receipt(rec,market,lock["quote"],lock.get("earlier_spread_quote") if market=="winner" else lock.get("input"),trial.timestamp(lock["captured"])):
                continue
            if week is not None and rec["week"] != week:
                continue
            counts["saved"] += 1
            if "final" not in r:
                counts["pending"] += 1
                continue
            h,a = r["final"]
            actual = h+a-lock["quote"]["values"][0] if market=="total" else h-a
            if actual==0:
                counts["push"] += 1
                continue
            chosen = 1 if rec["pick"] in ("home","over") else -1
            counts[trial.grade(chosen, actual)] += 1
            baseline = trial.outcomes(market,lock,r["final"])["ml"]
            counts["baseline_"+baseline] += 1
        report[market] = counts
    return report


def weekly_results(records):
    weeks = sorted({l["learned_ml"]["week"] for r in records.values() for l in r.get("markets", {}).values()
                    if isinstance(l.get("learned_ml"), dict) and trial.timestamp(l["learned_ml"].get("week"))})
    return {week:summarize(records, week) for week in weeks}
