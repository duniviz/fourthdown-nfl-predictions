"""Allow a full forecast refresh 80–150 minutes before a published kickoff."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from live.game_pregame_observations import dt

MIN_MINUTES = 80
MAX_MINUTES = 150
FRESH_MINUTES = 45
FORECAST_FRESH = timedelta(hours=2)
# Recovery may run slightly later than the normal forecast arm, but must
# leave the full T-45 capture window and at least 25 minutes of build time.
RECOVERY_MIN_MINUTES = 70
RECOVERY_MAX_MINUTES = 120


def recently_refreshed(data, now):
    generated = dt(data.get("generated_at_utc"))
    if generated is None:
        return False
    age = (now - generated).total_seconds() / 60
    return 0 <= age < FRESH_MINUTES


def due(games, now):
    return any(
        kickoff is not None
        and MIN_MINUTES <= (kickoff - now).total_seconds() / 60 <= MAX_MINUTES
        for game in games
        for kickoff in [dt(game.get("kickoff_utc"))]
    )


def due_games_covered(games, generated, now):
    """True when every kickoff already inside the 80–150 minute window has a 2-hour-fresh forecast."""
    due_kickoffs = []
    for game in games:
        kickoff = dt(game.get("kickoff_utc") if isinstance(game, dict) else None)
        if kickoff is None:
            continue
        minutes = (kickoff - now).total_seconds() / 60
        if MIN_MINUTES <= minutes <= MAX_MINUTES:
            due_kickoffs.append(kickoff)
    if not due_kickoffs or generated is None or generated > now:
        return False
    return all(kickoff - FORECAST_FRESH <= generated < kickoff for kickoff in due_kickoffs)


def failed_forecast_recovery_due(games, generated, now):
    """Only recover an uncovered future kickoff before the capture writer opens.

    A fresh, future-stamped, missing or malformed slate must never lead to a
    speculative recovery. Preserve a clear writer buffer for *every* upcoming
    kickoff; never compete with an imminent lock.
    """
    if now.tzinfo is None or not isinstance(games, list) or not games:
        return False
    kickoffs = [dt(game.get("kickoff_utc")) if isinstance(game, dict) else None
                for game in games]
    if any(k is None for k in kickoffs) or generated is None or generated > now:
        return False
    future = [k for k in kickoffs if k > now]
    if not future or min(future) - now < timedelta(minutes=RECOVERY_MIN_MINUTES):
        return False
    return any(
        timedelta(minutes=RECOVERY_MIN_MINUTES) <= k-now <= timedelta(minutes=RECOVERY_MAX_MINUTES)
        and generated < k-FORECAST_FRESH
        for k in future
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--recover-uncovered", action="store_true")
    args = parser.parse_args()
    path = Path("data/live-v2.json")
    data = json.loads(path.read_text()) if path.exists() else {}
    games = data.get("games", [])
    now = datetime.now(timezone.utc)
    generated = dt(data.get("generated_at_utc"))
    if args.recover_uncovered:
        if failed_forecast_recovery_due(games, generated, now):
            print("Bounded recovery due: an upcoming kickoff lacks a fresh forecast")
            return
        print("No safe uncovered kickoff for failed forecast recovery")
        raise SystemExit(1)
    if due(games, now):
        if recently_refreshed(data, now) and due_games_covered(games, generated, now):
            print("A fresh forecast already covers this kickoff; skipping a duplicate refresh")
            raise SystemExit(1)
        print(f"Forecast refresh due: kickoff is {MIN_MINUTES}–{MAX_MINUTES} minutes away")
        return
    print(f"No kickoff {MIN_MINUTES}–{MAX_MINUTES} minutes away")
    raise SystemExit(1)


if __name__ == "__main__":
    main()
