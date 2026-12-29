"""Approved, bounded scoring-band residual correction for unlocked NFL Regular totals."""
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from live.game_pregame_observations import dt
from live.pregame_capture_guard import LOCK_LEAD
from live.publish_regular_margin import final_ids

VERSION = "regular-total-band-v1"
MAX_QUOTE_AGE = timedelta(hours=36)
SHRINKAGE = 0.5
PRIOR = 8
CAP = 8.0

def finite(x):
    return type(x) in (int, float) and math.isfinite(x)

def band(line):
    return "low" if line <= 42 else "mid" if line <= 47 else "high"

def training(locks, finals, season, week):
    """One exact official pregame-final pair, from completed earlier weeks only."""
    result = {"low": [], "mid": [], "high": []}
    by_id = {r["game_id"]: r for r in finals if r.get("game_id")}
    seen = set()
    for row in locks:
        gid = row.get("game_id")
        final = by_id.get(gid)
        if not gid or gid in seen or not final or row.get("lock_status") != "official":
            continue
        if row.get("season") != season or type(row.get("week")) is not int or row["week"] >= week:
            continue
        if any(final.get(k) != row.get(k) for k in ("dk_total", "forecast_at_utc", "dk_at_utc", "week", "season", "kickoff_utc", "lock_status")):
            continue
        kickoff, forecast, quote = (dt(row.get(k)) for k in ("kickoff_utc", "forecast_at_utc", "dk_at_utc"))
        if not all((kickoff, forecast, quote)) or max(forecast, quote) >= kickoff:
            continue
        line, actual_h, actual_a = row.get("dk_total"), final.get("home_score"), final.get("away_score")
        recorded = row.get("projected_total")
        # Keep the band's historical target independent of the newer QBR overlay.
        # A malformed QBR receipt cannot be treated as an unadjusted baseline.
        if row.get("regular_ppp_calibration") is not None:
            from live.publish_regular_ppp import unshift as unshift_ppp
            try:
                recorded,bh,ba,_=unshift_ppp(row)
                row={**row,"projected_total":recorded,"projected_home_score":bh,"projected_away_score":ba}
            except ValueError:
                continue
        if row.get("regular_qbr_calibration") is not None:
            from live.publish_regular_qbr import unshift
            try:
                recorded,_,_,_=unshift(row)
            except ValueError:
                continue
        meta = row.get("regular_total_calibration")
        # Future locks retain the underlying forecast so the same adjustment is
        # never trained on its own corrected outputs as if they were baseline.
        if isinstance(meta, dict):
            baseline = meta.get("base_total")
            if (meta.get("version") != VERSION or not finite(baseline) or
                    not finite(meta.get("delta")) or not finite(recorded) or
                    abs(baseline + meta["delta"] - recorded) > 0.011):
                continue
        else:
            baseline = recorded
        if not all(finite(v) for v in (line, actual_h, actual_a, baseline)) or line <= 0 or min(actual_h, actual_a, baseline) < 0:
            continue
        result[band(line)].append(actual_h + actual_a - baseline)
        seen.add(gid)
    return result

def exact_quote(g, quotes, forecast_at):
    kick = dt(g.get("kickoff_utc"))
    eligible = []
    for q in quotes:
        if q.get("bookmaker") != "draftkings" or q.get("home") != g.get("home") or q.get("away") != g.get("away"):
            continue
        if dt(q.get("commence_time")) != kick:
            continue
        line = q.get("total")
        quote = dt(q.get("total_last_verified_at_utc"))
        observed = dt(q.get("total_observed_at_utc"))
        if (not finite(line) or line <= 0 or not quote or not observed or
                not forecast_at - MAX_QUOTE_AGE <= quote <= observed <= forecast_at < kick or
                observed - quote > timedelta(hours=2)):
            continue
        eligible.append((observed, quote, line))
    return max(eligible, default=None)

def apply(data, history, locks, finals, quotes, now, enabled=True):
    stamp = dt(data.get("generated_at_utc"))
    if not enabled or not stamp or stamp > now:
        return 0
    locked = final_ids(locks)
    counts = {}
    applied = 0
    for g in data.get("games", []):
        gid = str(g.get("game_id"))
        kick = dt(g.get("kickoff_utc"))
        if gid in locked or not kick or now >= kick - LOCK_LEAD or g.get("regular_total_calibration"):
            continue
        base, margin, h, a = (g.get(k) for k in ("projected_total", "projected_margin_home", "projected_home_score", "projected_away_score"))
        if not all(finite(v) for v in (base, margin, h, a)) or base <= 0 or min(h,a) < 0:
            continue
        # If an active runtime actually replaced this total rather than only
        # supplying a separate comparison, do not overlay the other model.
        if g.get("game_ml_shadow",{}).get("markets",{}).get("game_total",{}).get("active") is True:
            continue
        q = exact_quote(g, quotes, stamp)
        if not q:
            continue
        observed, quote, line = q
        season, week = g.get("season"), g.get("week")
        if type(season) is not int or type(week) is not int:
            continue
        key = (season, week)
        if key not in counts:
            counts[key] = training(locks, finals, season, week)
        cohort = counts[key][band(line)]
        if not cohort:
            continue
        residual = sum(cohort) / (len(cohort) + PRIOR)
        delta = round(SHRINKAGE * max(-CAP, min(CAP, residual)), 2)
        total = round(base + delta, 2)
        if total <= abs(margin) or min(h + delta/2, a + delta/2) < 0:
            continue
        meta = {"version":VERSION,"band":band(line),"sample_games":len(cohort),
                "training_season":season,"training_before_week":week,"shrinkage":SHRINKAGE,
                "base_total":base,"base_home_score":h,"base_away_score":a,"delta":delta,
                "dk_total":line,"dk_quote_at_utc":quote.isoformat(),"dk_observed_at_utc":observed.isoformat()}
        # Shift both sides equally; preserve exact model margin/winner and
        # the previous integer-margin simulation draws separately in simulate.py.
        g.update(projected_total=total,projected_home_score=round(h+delta/2,1),
                 projected_away_score=round(a+delta/2,1),regular_total_calibration=meta)
        applied += 1
        # The archive retains earlier generations (usually only the first
        # release of the week); touch only rows from this same new generation.
        for old in history.get("games",[]):
            if old.get("game_id") != gid or dt(old.get("published_at_utc")) != stamp:
                continue
            # Only copy a coherent version of the same baseline. A different
            # history row is not silently relabeled as this forecast.
            if all(old.get(k)==v for k,v in (("projected_total",base),("projected_home_score",h),("projected_away_score",a))) and old.get("projected_margin_home")==margin:
                old.update(projected_total=g["projected_total"],projected_home_score=g["projected_home_score"],
                           projected_away_score=g["projected_away_score"],regular_total_calibration=dict(meta))
    return applied

def main():
    root = Path("data")
    if os.environ.get("FOURTHDOWN_REGULAR_TOTAL_CALIBRATION") == "off":
        print("Regular total band correction disabled")
        return
    live, hist = root/"live-v2.json", root/"v2-history.json"
    data, history = (json.loads(p.read_text()) for p in (live,hist))
    try:
        locks=json.loads((root/"game-official-pregame-locks.json").read_text())["records"]
        finals=json.loads((root/"game-official-results.json").read_text())["rows"]
        quotes=json.loads((root/"dk-game-odds.json").read_text())["games"]
    except (OSError, ValueError, KeyError):
        print("No verified regular-total calibration inputs; retaining baseline")
        return
    count=apply(data,history,locks,finals,quotes,datetime.now(timezone.utc))
    if count:
        for path,value in ((live,data),(hist,history)):
            pending=path.with_suffix(".regular-total.tmp")
            pending.write_text(json.dumps(value,indent=2,allow_nan=False)+"\n")
            pending.replace(path)
    print(f"{VERSION}: {count} eligible Regular game totals; margin and ML unchanged")

if __name__=="__main__":
    main()

