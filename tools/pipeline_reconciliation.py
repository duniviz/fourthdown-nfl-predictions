"""Read-only checks at the capture and Model Lab publication boundaries.

No extra bookmaker calls. A missing line is not a loss or a reason to erase
valid grades. Missing proof for a published model or a dropped eligible grade
is a workflow failure, after preserving the usable records.
"""
import argparse
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from live.dk_identity import team
from tools.weekly_card_comparison import (
    COUNT_MARKETS, MARKETS, batch_value, count_lock_key, count_pair,
    embedded_game_cards, number, pick_result, saved_batch_value, saved_game_line, stamp, unique_map,
)

DATA = Path("data")
GAME_MARKETS = {"game_margin_home": "projected_margin_home", "game_total": "projected_total"}
GRADE_TYPES = {"hit", "miss", "push", "no_pick"}
FINAL_LOCKS = {"official", "last_available", "forecast_only"}


def key(row):
    return tuple(str(row.get(k)) for k in ("game_id", "player_id", "market"))


def valid_snapshot(row, kickoff):
    forecast, saved = stamp(row.get("captured_at")), stamp(row.get("saved_at_utc"))
    return bool(stamp(row.get("kickoff")) == kickoff and forecast and saved and forecast <= saved < kickoff
                and number(row.get("projection")) is not None)


def player_line(row):
    observed, saved = stamp(row.get("dk_captured_at")), stamp(row.get("saved_at_utc"))
    return number(row.get("dk_line")) if observed and saved and observed <= saved else None


def game_pick(lock, market, kickoff):
    captured, forecast = stamp(lock.get("captured_at_utc")), stamp(lock.get("forecast_at_utc"))
    if not (lock.get("lock_status") in FINAL_LOCKS and stamp(lock.get("kickoff_utc")) == kickoff
            and forecast and captured and forecast <= captured < kickoff):
        return None
    shadow = number((lock.get("game_ml_shadow") or {}).get("markets", {}).get(market, {}).get("candidate"))
    if shadow is None:
        return None
    return saved_batch_value(embedded_game_cards(lock, market, kickoff), shadow, forecast, captured, kickoff)


def offered(batch, kickoff, now):
    """A candidate in the checked-out published artifact is expected only if usable."""
    source = stamp(batch.get("source_forecast_at_utc")) or stamp(batch.get("generated_at_utc"))
    saved = min(now, kickoff - timedelta(microseconds=1))
    return bool(stamp(batch.get("kickoff_utc")) == kickoff and
                batch_value(batch, None, source, saved, kickoff) is not None)


def scoreboard_games(events):
    """Use the saved scoreboard to retain games that disappear from the live slate."""
    for event in events:
        competition = next(iter(event.get("competitions") or []), {})
        status = (competition.get("status") or event.get("status") or {}).get("type") or {}
        if str(status.get("name", "")).upper() in {"STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_CANCELLED"}:
            continue
        sides = {c.get("homeAway"): team((c.get("team") or {}).get("abbreviation"))
                 for c in competition.get("competitors", [])}
        try:
            season = int(event["season"]["year"])
            week = int(event["week"]["number"])
        except (KeyError, TypeError, ValueError):
            continue
        kickoff = competition.get("date") or event.get("date")
        if not sides.get("away") or not sides.get("home") or not stamp(kickoff):
            continue
        yield {"game_id": f"{season}_{week:02}_{sides['away']}_{sides['home']}",
               "kickoff_utc": kickoff,
               "final": status.get("state") == "post" and status.get("completed") is True}


def capture_check(games, locks, snapshots, batches, now, early_minutes=22):
    errors, warnings, summary = [], [], []
    saved_locks = unique_map(locks, lambda r: str(r.get("game_id")))
    by_game = defaultdict(list)
    by_key = defaultdict(list)
    for row in snapshots:
        by_game[str(row.get("game_id"))].append(row)
    for b in batches:
        by_key[key(b)].append(b)
    for game in games:
        kickoff = stamp(game.get("kickoff_utc"))
        # Give T-30 a short runner grace period; still catch gaps before kickoff when the cron lands in time.
        if not kickoff or not kickoff - timedelta(minutes=early_minutes) <= now < kickoff + timedelta(hours=3):
            continue
        gid = str(game["game_id"])
        lock = saved_locks.get(gid, {})
        forecast, captured = stamp(lock.get("forecast_at_utc")), stamp(lock.get("captured_at_utc"))
        valid = (lock.get("lock_status") in FINAL_LOCKS and stamp(lock.get("kickoff_utc")) == kickoff
                 and forecast and captured and forecast <= captured <= now and captured < kickoff
                 and all(number(lock.get(f)) is not None for f in GAME_MARKETS.values()))
        if not valid:
            errors.append(f"{gid}: no valid final pregame team forecast lock")
        else:
            for market in GAME_MARKETS:
                known = any(offered(b, kickoff, captured) for b in by_key[(gid, "GAME", market)])
                if game_pick(lock, market, kickoff) is None:
                    if known:
                        errors.append(f"{gid} / {market}: saved ML candidate missing matching proof in team lock")
                    else:
                        warnings.append(f"{gid} / {market}: no eligible ML pick available at lock")
                if saved_game_line(lock, market, captured) is None:
                    warnings.append(f"{gid} / {market}: verified DraftKings line unavailable")
        rows = [r for r in by_game[gid] if valid_snapshot(r, kickoff) and stamp(r["saved_at_utc"]) <= now]
        if not rows:
            errors.append(f"{gid}: no valid pregame player snapshots")
        lined = [r for r in rows if player_line(r) is not None]
        if rows and not lined:
            warnings.append(f"{gid}: no verified player DraftKings lines")
        expected, missing = Counter(), Counter()
        for row in lined:
            if row.get("market") not in COUNT_MARKETS or not row.get("count_source_sha256"):
                continue
            if any(offered(b, kickoff, stamp(row["saved_at_utc"])) for b in by_key[key(row)]):
                expected[row["market"]] += 1
                if count_pair(row, row.get("count_ml_card_evidence")) is None:
                    missing[row["market"]] += 1
        for market, total in missing.items():
            errors.append(f"{gid} / {market}: {total} of {expected[market]} lined count props lack matching pregame ML proof")
        summary.append(f"{gid}: {len(rows)} player forecasts, {len(lined)} verified lines, "
                       f"{sum(expected.values())-sum(missing.values())}/{sum(expected.values())} expected lined count picks captured")
    return errors, warnings, summary


def grade_check(locks, snapshots, game_results, player_results, report, recoveries, now, scoreboard=()):
    errors, warnings, summary = [], [], []
    finals = unique_map([r for r in game_results if number(r.get("home_score")) is not None
                         and number(r.get("away_score")) is not None], lambda r: str(r.get("game_id")))
    finals = {gid: r for gid, r in finals.items()
              if (kickoff := stamp(r.get("kickoff_utc"))) and now - timedelta(days=8) <= kickoff < now}
    for game in scoreboard:
        kickoff = stamp(game["kickoff_utc"])
        gid = game["game_id"]
        if (game.get("final") and kickoff and now - timedelta(days=2) <= kickoff <= now - timedelta(hours=8)
                and gid not in finals):
            errors.append(f"{gid}: scoreboard final but official game grading row is missing")
    actuals = unique_map([r for r in player_results if not r.get("dnp") and r.get("played") is not False],
                         lambda r: (str(r.get("game_id")), str(r.get("player_id")), r.get("stat_key")))
    published = Counter()
    for week in report.get("weeks", []):
        for market in week.get("markets", []):
            for row in market.get("details", []):
                if row.get("regular_pick_result") in GRADE_TYPES and row.get("ml_pick_result") in GRADE_TYPES:
                    published[(str(row.get("game_id")), market.get("market"), row.get("label"),
                               number(row.get("dk_line")), row["regular_pick_result"], row["ml_pick_result"])] += 1
    expected = Counter()

    def expect(gid, market, label, projection, pair, actual, line):
        if None not in (projection, pair, actual, line):
            expected[(gid, market, label, line, pick_result(market, projection, actual, line),
                      pick_result(market, pair[0], actual, line))] += 1

    for gid, lock in unique_map(locks, lambda r: str(r.get("game_id"))).items():
        if gid not in finals:
            continue
        final = finals[gid]
        kickoff = stamp(final["kickoff_utc"])
        home, away = number(final["home_score"]), number(final["away_score"])
        captured = stamp(lock.get("captured_at_utc"))
        label = f'{lock.get("away")} @ {lock.get("home")}'
        for market, field in GAME_MARKETS.items():
            pair = game_pick(lock, market, kickoff)
            if pair:
                actual = home - away if market == "game_margin_home" else home + away
                expect(gid, market, label, number(lock.get(field)), pair, actual,
                       saved_game_line(lock, market, captured))

    recovered = unique_map(recoveries, lambda r: count_lock_key(r["lock"]))
    for row in unique_map(snapshots, key).values():
        gid, pid, market = key(row)
        if gid not in finals or market not in COUNT_MARKETS:
            continue
        kickoff = stamp(finals[gid]["kickoff_utc"])
        if not valid_snapshot(row, kickoff):
            continue
        if row.get("count_source_sha256"):
            pair = count_pair(row, row.get("count_ml_card_evidence"))
        elif (cert := recovered.get(count_lock_key(row))):
            pair = count_pair({**row, "count_source_sha256": cert.get("count_source_sha256")}, cert.get("batch"))
        else:
            continue
        stat = actuals.get((gid, pid, MARKETS[market]), {})
        regular = number(row.get("projection"))
        archived = number(stat.get("projection"))
        if archived is not None and abs(regular - archived) <= .11:
            expect(gid, MARKETS[market], str(row.get("player") or pid), regular, pair,
                   number(stat.get("actual")), player_line(row))

    for (gid, market, label, line, reg, ml), count in (expected - published).items():
        errors.append(f"{gid} / {market} / {label}: {count} expected grade(s) absent or changed "
                      f"(line {line:g}, Regular {reg}, ML {ml})")
    for gid in sorted(finals):
        n = sum(v for k, v in expected.items() if k[0] == gid)
        if n:
            missing = sum(v for k, v in (expected - published).items() if k[0] == gid)
            summary.append(f"{gid}: {n-missing}/{n} verifiable team and count-prop grades published")
    return errors, warnings, summary


def read(name):
    return json.loads((DATA / name).read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("capture", "grades"))
    parser.add_argument("--at-lock", action="store_true", help="Audit immediately after the official capture job")
    parser.add_argument("--at", help="UTC timestamp for a read-only historical replay")
    args = parser.parse_args()
    now = stamp(args.at) if args.at else datetime.now(timezone.utc)
    if now is None:
        parser.error("--at must include a UTC offset")
    locks = read("game-official-pregame-locks.json")["records"]
    snapshots = read("pregame-snapshots.json")["records"]
    scoreboard_path = DATA / "espn-scoreboard-backup.json"
    scoreboard = list(scoreboard_games(read(scoreboard_path.name).get("events", []))) if scoreboard_path.exists() else []
    if args.stage == "capture":
        games = {g["game_id"]: g for g in scoreboard}
        games.update({g["game_id"]: g for g in read("live-v2.json")["games"]})
        errors, warnings, summary = capture_check(games.values(), locks, snapshots,
                                                  read("ml-card-batches.json")["rows"], now,
                                                  early_minutes=30 if args.at_lock else 22)
    else:
        path = DATA / "count-prop-lineage-recovered.json"
        recovered = json.loads(path.read_text()).get("records", []) if path.exists() else []
        errors, warnings, summary = grade_check(locks, snapshots, read("game-official-results.json")["rows"],
                                                read("player-results.json")["rows"],
                                                read("weekly-card-comparison.json"), recovered, now, scoreboard)
    lines = [f"## FourthDown {args.stage} reconciliation", "",
             *(f"- {x}" for x in summary), *(f"- ⚠️ {x}" for x in warnings), *(f"- ❌ {x}" for x in errors)]
    if not (summary or warnings or errors):
        lines.append("No games in this check's window with eligible records.")
    print("\n".join(lines))
    if (path := os.environ.get("GITHUB_STEP_SUMMARY")):
        with open(path, "a", encoding="utf-8") as summary_file:
            summary_file.write("\n".join(lines) + "\n")
    for problem in warnings:
        print(f"::warning::{problem}")
    for problem in errors:
        print(f"::error::{problem}")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
