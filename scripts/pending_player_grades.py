"""Find recent finals with saved pregame observations awaiting official grading.

ESPN name matches are scheduling hints only. The grader still needs the
nflverse completed game and numeric player stat matched by stable player ID.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path


def parsed(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return stamp.astimezone(timezone.utc) if stamp.tzinfo else None
    except (ValueError, TypeError):
        return None


def eligible_key(row):
    kickoff = parsed(row.get("kickoff_utc") or row.get("kickoff"))
    forecast = parsed(row.get("forecast_captured_at_utc") or row.get("captured_at"))
    quote = parsed(row.get("dk_quote_time") or row.get("dk_captured_at"))
    if not kickoff or not forecast or not forecast < kickoff:
        return None
    if row.get("dk_line") is not None and (not quote or not quote < kickoff):
        return None
    return identity(row)


def identity(row):
    values = tuple(str(row.get(k) or "") for k in ("game_id", "player_id", "stat_key"))
    return values if all(values) else None


def canonical(name):
    return re.sub(r"[^A-Z0-9]", "", str(name or "").upper())


def pending_games(observations, finals, grades, now=None):
    now = now or datetime.now(timezone.utc)
    graded = {identity(row) for row in grades}
    markets = {"passing_yards","attempts","completions","passing_tds","interceptions",
               "rushing_yards","carries","rushing_tds","receiving_yards","receptions","receiving_tds"}
    evidence = {(str(row.get("game_id")), canonical(row.get("player")))
                for row in finals if row.get("event_id") and
                str(row.get("source", "")).startswith("ESPN final box score") and
                row.get("actual") is not None}
    pending = set()
    for row in observations:
        key = eligible_key(row)
        if not key or key in graded or key[2] not in markets:
            continue
        kickoff = parsed(row.get("kickoff_utc") or row.get("kickoff"))
        # Retry recent incomplete sources on the existing collector cadence;
        # older rows remain eligible for the normal full weekly grading.
        if not now - timedelta(days=10) <= kickoff < now:
            continue
        if (key[0], canonical(row.get("player"))) in evidence:
            pending.add(key[0])
    return pending


def load_pending(data=Path("data")):
    def rows(name, key):
        path = data / name
        return json.loads(path.read_text()).get(key, []) if path.exists() else []
    return pending_games(rows("player-history.json", "players"),
                         rows("player-final-stats.json", "rows"),
                         rows("player-results.json", "rows"))


if __name__ == "__main__":
    print("true" if load_pending() else "false")
