"""Identity of an exact count-prop forecast, independent of feed publication time."""
import hashlib
import json

COUNT_MARKETS = frozenset({
    "player_pass_attempts", "player_pass_completions", "player_rush_attempts", "player_receptions",
})


def count_row_hash(row):
    # Hash the full producer row, not just the displayed (rounded) projection.
    payload = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
