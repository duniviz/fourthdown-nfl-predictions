"""Prospective college model comparison; the public boards only need its tallies."""
import json
import math
import os
import tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOCK_START = timedelta(minutes=55)
LOCK_END = timedelta(minutes=10)
EARLY_END = timedelta(minutes=85)
EARLY_REFRESH = timedelta(minutes=130)
MAX_QUOTE_AGE = timedelta(hours=2)
FIELDS = {"winner": ("moneyline", ("home_moneyline", "away_moneyline")),
          "spread": ("home_spread", ("home_spread",)), "total": ("total", ("total",))}
MODELS = ("regular", "ml", "hybrid")
STATES = ("hit", "miss", "push", "no_pick", "unavailable")


def timestamp(value):
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return date if date.tzinfo else None
    except (TypeError, ValueError, AttributeError):
        return None


def read(path):
    return json.loads(path.read_text()) if path.exists() else {}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(data, f, separators=(",", ":"), allow_nan=False)
        f.write("\n")
    os.replace(f.name, path)


def archive(output, season, official_output):
    # Local previews never change the repository's archive.
    root = Path("research/ncaa/live") if output == official_output else output.parent / "ncaa-live"
    return root / output.stem / f"{season}.json"


def picks_due(games, records, now, time, include_early=True):
    for g in games:
        if g.scores is not None:
            continue
        delta = time(g) - now
        entry = records.get(g.id, {})
        if timestamp(entry.get("kickoff")) != time(g):
            entry = {}
        if LOCK_END <= delta <= LOCK_START and len(entry.get("markets", {})) < len(FIELDS):
            return True
        if include_early and EARLY_END <= delta <= EARLY_REFRESH and len(entry.get("early", {})) < len(FIELDS):
            return True
    return False


def finals_due(games, records, time):
    return any(g.scores is not None and g.id in records and
               timestamp(records[g.id].get("kickoff")) == time(g) and
               records[g.id].get("markets") and
               records[g.id].get("final") != list(g.scores) for g in games)


def direction(n):
    return (n > 0) - (n < 0)


def grade(value, actual):
    if not actual:
        return "push"
    if not value:
        return "no_pick"
    return "hit" if value == direction(actual) else "miss"


def price_prob(value):
    return abs(value) / (abs(value) + 100) if value < 0 else 100 / (value + 100)


def snapshot(lines, market, kickoff, now):
    if not lines.get("event_id") or lines.get("source") != "DraftKings via ParlayAPI":
        return None
    field, keys = FIELDS[market]
    seen, quoted = timestamp(lines.get("observed_at")), timestamp(lines.get(field+"_updated_at"))
    if not seen or not quoted or not seen - MAX_QUOTE_AGE <= quoted <= seen <= now < kickoff:
        return None
    values = [lines.get(k) for k in keys]
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values):
        return None
    if market == "winner" and not all(abs(v) >= 100 for v in values):
        return None
    if market == "total" and values[0] <= 0:
        return None
    return {"event_id": lines["event_id"], "observed": seen.isoformat(), "quoted": quoted.isoformat(),
            "values": values}


def capture(records, rows, games, now, time, clock=None):
    """Freeze each market once, with a distinct earlier input for the shadow blend."""
    by_id = {g.id: g for g in games}
    for row in rows:
        g = by_id[row["id"]]
        captured = clock() if clock else now
        kickoff = time(g)
        delta = kickoff - captured
        if g.scores is not None or delta < LOCK_END:
            continue
        identity = {"kickoff": kickoff.isoformat(), "teams": [g.home_id, g.away_id]}
        # No silent bad matches, even if a schedule vendor reuses an ID.
        if not all(identity["teams"]) or g.home_id == g.away_id:
            continue
        record = records.get(g.id, {})
        if any(record.get(key) != value for key, value in identity.items()):
            record = {}
        if not record:
            record = {**identity, "early": {}, "markets": {}}
        for market in FIELDS:
            quote = snapshot(row["lines"], market, kickoff, captured)
            if not quote:
                continue
            observed_delta = kickoff - timestamp(quote["observed"])
            if min(delta, observed_delta) >= EARLY_END and market not in record["markets"]:
                record["early"][market] = quote
            elif LOCK_END <= delta <= LOCK_START and LOCK_END <= observed_delta <= LOCK_START and market not in record["markets"]:
                old = record["early"].get(market)
                if old and (old["event_id"] != quote["event_id"] or
                            not timedelta(minutes=30) <= timestamp(quote["observed"])-timestamp(old["observed"]) <= timedelta(days=7) or
                            timestamp(old["quoted"]) > timestamp(quote["quoted"])):
                    old = None
                earlier_spread = record["early"].get("spread") if market == "winner" else None
                if earlier_spread and (earlier_spread["event_id"] != quote["event_id"] or
                        not timedelta(minutes=30) <= timestamp(quote["observed"])-timestamp(earlier_spread["observed"]) <= timedelta(days=7)):
                    earlier_spread = None
                record["markets"][market] = {
                    "captured": captured.isoformat(), "quote": quote, "input": old,
                    "earlier_spread": earlier_spread["values"][0] if earlier_spread else None,
                    "earlier_spread_quote": earlier_spread,
                    "variant": row.get("ml_variant", "baseline"),
                    "regular_input": row.get("regular_input", {}).get("source"),
                    "models": {m: [row[m]["home_margin"], row[m]["total"]] for m in ("regular", "ml")},
                }
                receipt = row.get("ml_learned", {}).get(market)
                if receipt and market in ("winner", "total"):
                    from college_basketball.adaptive_markets import valid_receipt
                    if valid_receipt(receipt, market, quote, earlier_spread if market == "winner" else old, captured):
                        record["markets"][market]["learned_ml"] = receipt
        if record["early"] or record["markets"]:
            records[g.id] = record
    for ident, record in records.items():
        g = by_id.get(ident)
        if (g and g.scores is not None and time(g) < now and
                timestamp(record["kickoff"]) == time(g) and record["teams"] == [g.home_id, g.away_id] and
                record["markets"]):
            record["final"] = list(g.scores)
    return summarize(records)


def outcomes(market, lock, final):
    h, a = final
    values = lock["quote"]["values"]
    picks = lock["models"]
    early = lock["input"]["values"] if lock["input"] else None
    if market == "winner":
        actual = h-a
        result = {m: grade(direction(p[0]), actual) for m, p in picks.items()}
        result["draftkings"] = grade(direction(price_prob(values[0])-price_prob(values[1])), actual)
        # A point spread, not implied probability, is the input to the margin blend.
        old_spread = lock.get("earlier_spread")
        result["hybrid"] = grade(direction((picks["ml"][0] - old_spread)/2), actual) if old_spread is not None else "unavailable"
        return result
    is_spread = market == "spread"
    actual = (h-a+values[0]) if is_spread else (h+a-values[0])
    i = 0 if is_spread else 1
    ref = -values[0] if is_spread else values[0]
    result = {m: grade(direction(round(p[i]-ref,6)), actual) for m,p in picks.items()}
    result["hybrid"] = (grade(direction(round((picks["ml"][i]+(-early[0] if is_spread else early[0]))/2-ref,6)), actual)
                        if early else "unavailable")
    return result


def summarize(records):
    summary = {}
    for market in FIELDS:
        models = (*MODELS, "draftkings") if market == "winner" else MODELS
        counts = {m: Counter({s: 0 for s in STATES}) for m in models}
        paired = {"games": 0, "disagreements": 0, "ml_disagreement_hits": 0,
                  "hybrid_disagreement_hits": 0, **{m+"_hits": 0 for m in models}}
        captured = graded = 0
        for record in records.values():
            lock = record["markets"].get(market)
            if not lock:
                continue
            captured += 1
            if "final" not in record:
                continue
            graded += 1
            grades = outcomes(market, lock, record["final"])
            for model, result in grades.items():
                counts[model][result] += 1
            if all(grades[m] in ("hit", "miss") for m in models):
                paired["games"] += 1
                for model in models:
                    paired[model+"_hits"] += grades[model] == "hit"
                if grades["ml"] != grades["hybrid"]:
                    paired["disagreements"] += 1
                    paired["ml_disagreement_hits"] += grades["ml"] == "hit"
                    paired["hybrid_disagreement_hits"] += grades["hybrid"] == "hit"
        summary[market] = {"captured": captured, "graded": graded, "models": counts, "paired": paired}
    return summary


def legacy_summary(results):
    tally = {}
    compared = [r for r in results if any(
        all(k in r.get("lines", {}) for k in keys) for _, keys in FIELDS.values())]
    for market in FIELDS:
        matched = [r for r in compared if all(r["grades"][m][market] in ("hit", "miss") for m in ("regular","ml"))]
        tally[market] = {"games": len(matched),
                         **{m+"_hits": sum(r["grades"][m][market] == "hit" for r in matched) for m in ("regular","ml")},
                         "pushes": sum(r["grades"]["regular"][market] == "push" for r in compared)}
    return tally


def coverage(upcoming, events, state):
    dk = [e for e in events if any(b.get("key") == "draftkings" for b in e.get("bookmakers", []))]
    ids = {str(e["id"]) for e in dk if e.get("id")}
    matched = {str(r["lines"]["event_id"]) for r in upcoming if r["lines"].get("event_id")}
    return {"status": state, "scheduled": len(upcoming), "with_lines": sum(bool(r["lines"]) for r in upcoming),
            "draftkings_events": len(dk), "matched_events": len(ids & matched),
            "unmatched_events": len(ids - matched)}


def saved_display_quote(record, game, kickoff, now):
    """Last genuine pregame quote, display only. Never feed it into capture."""
    if (not isinstance(record,dict) or timestamp(record.get("kickoff"))!=kickoff
            or record.get("teams")!=[game.home_id,game.away_id] or kickoff<=now):
        return {}
    candidates={}
    for market,(field,keys) in FIELDS.items():
        for q in (record.get("early",{}).get(market),record.get("markets",{}).get(market,{}).get("quote")):
            if not isinstance(q,dict) or not q.get("event_id"):
                continue
            seen,quoted=timestamp(q.get("observed")),timestamp(q.get("quoted"))
            values=q.get("values",[])
            if not (seen and quoted and seen-MAX_QUOTE_AGE<=quoted<=seen<=now<kickoff
                    and len(values)==len(keys) and all(type(v) in (int,float) and math.isfinite(v) for v in values)):
                continue
            if (market=="winner" and not all(abs(v)>=100 for v in values)) or (market=="total" and values[0]<=0):
                continue
            event=q["event_id"]
            by_market=candidates.setdefault(event,{})
            if market not in by_market or seen>by_market[market][0]:
                by_market[market]=(seen,quoted,values)
    if not candidates:
        return {}
    event, quotes=max(candidates.items(),key=lambda x:max(q[0] for q in x[1].values()))
    result={"display_only":True,"source":"DraftKings last saved quote","observed_at":min(q[0] for q in quotes.values()).isoformat(),
            "event_id":event}
    for market,(seen,quoted,values) in quotes.items():
        field,keys=FIELDS[market]
        result.update(zip(keys,values))
        result[field+"_updated_at"]=quoted.isoformat()
    return result
