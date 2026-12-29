"""Identity of an exact count-prop forecast, independent of feed publication time."""
from datetime import datetime, timedelta, timezone
import hashlib
import json

COUNT_MARKETS = frozenset({
    "player_pass_attempts", "player_pass_completions", "player_rush_attempts", "player_receptions",
})


def count_row_hash(row):
    # Hash the full producer row, not just the displayed (rounded) projection.
    payload = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def publication_window_open(live, now):
    """Do not replace the source feed during any current game's capture window."""
    for game in live.get('games', []):
        try:
            kickoff = datetime.fromisoformat(str(game.get('kickoff_utc')).replace('Z', '+00:00'))
            if kickoff.tzinfo is None:
                continue
        except (TypeError, ValueError):
            continue
        if now < kickoff <= now + timedelta(minutes=30):
            return False
    return True


def same_rotation_source(live, rotation):
    return (rotation.get('research_only') is True
            and (rotation.get('season'), rotation.get('week'), rotation.get('forecast_generated_at_utc'))
            == (live.get('season'), live.get('week'), live.get('generated_at_utc'))
            and bool(live.get('generated_at_utc')))


def publication_state(live, count, rotation, now, batches=None):
    """0 safe; 2 expected capture window; 1 mismatched producer identity."""
    if not publication_window_open(live, now):
        return 2
    if not same_rotation_source(live, rotation):
        return 1
    if ((count.get('season'), count.get('week')) != (live.get('season'), live.get('week'))
            or not count.get('generated_at_utc')
            or rotation.get('count_generated_at_utc') != count.get('generated_at_utc')):
        return 1
    # All displayed count candidates must share this exact producer row.
    # Unsupported markets and absent qualified candidates remain unclaimed.
    def key(row, market_key):
        return (str(row.get('game_id')), str(row.get('player_id')), row.get(market_key))
    count_keys={}
    for row in count.get('players', []):
        count_keys.setdefault(key(row,'market_key'), []).append(row)
    batch_keys={}
    for row in (batches or {}).get('rows', []):
        batch_keys.setdefault(key(row,'market'), []).append(row)
    for candidate in rotation.get('candidates', []):
        if candidate.get('market') not in COUNT_MARKETS:
            continue
        k=key(candidate,'market');matches=count_keys.get(k,[])
        if (len(matches)!=1
                or candidate.get('source_forecast_at_utc')!=count['generated_at_utc']
                or candidate.get('count_source_sha256')!=count_row_hash(matches[0])
                or (batches is not None and batch_keys.get(k)!=[candidate])):
            return 1
    return 0


if __name__ == '__main__':
    from pathlib import Path
    def load(filename):
        return json.loads((Path('data') / filename).read_text())
    state = publication_state(load('live-v2.json'), load('count-projections.json'),
                              load('ml-card-rotation.json'), datetime.now(timezone.utc), load('ml-card-batches.json'))
    if state == 2:
        print('Count publication deferred: a game is within 30 minutes of kickoff.')
    elif state == 1:
        print('::error::Count forecast and ML rotation do not share the same producer identity.')
    raise SystemExit(state)
