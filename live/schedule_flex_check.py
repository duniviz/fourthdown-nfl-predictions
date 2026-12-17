"""Wake the forecast when a fresh scoreboard shows a kickoff move or weekly rollover."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from live.verified_scoreboard_kickoffs import scoreboard_kickoffs, stamp


def changed_games(live, feed, now):
    if not isinstance(live, dict) or not isinstance(live.get('games'), list):
        return []
    rows = []
    for g in live['games']:
        try:
            old = stamp(g.get('kickoff_utc'))
            if not old or old <= now:
                continue
            rows.append({'game_id': str(g['game_id']), 'season': int(g['season']),
                         'week': int(g['week']), 'game_type': 'REG',
                         'home_team': g['home'], 'away_team': g['away'],
                         'gameday': old.date().isoformat(), 'old_kickoff': old})
        except (KeyError, TypeError, ValueError):
            continue
    verified = scoreboard_kickoffs(rows, feed, now)
    result = []
    for row in rows:
        new = verified.get(row['game_id'])
        if new and new - now >= timedelta(minutes=15) and abs(new - row['old_kickoff']) > timedelta(minutes=1):
            result.append(row['game_id'])
    return result


def next_week_due(live, feed, now):
    """Allow a forecast-only rollover from a fresh, unambiguous ESPN slate."""
    if not isinstance(live, dict) or not isinstance(feed, dict):
        return False
    games, events = live.get('games'), feed.get('events')
    if not isinstance(games, list) or not games or not isinstance(events, list):
        return False
    try:
        season, week = int(live['season']), int(live['week'])
        prior = [stamp(g['kickoff_utc']) for g in games]
    except (KeyError, TypeError, ValueError):
        return False
    # Finish the old slate before changing the board. The generator still
    # validates the schedule and runs the normal forecast/publish checks.
    if not 1 <= week < 18 or any(not k or k > now - timedelta(hours=6) for k in prior):
        return False

    rows = []
    for event in events:
        try:
            if (int(event['season']['year']), int(event['week']['number'])) != (season, week + 1):
                continue
            if event['season']['type'] != 2:
                continue
            when = stamp(event['date'])
            state = event['status']['type']['state']
            if not when or state != 'pre' or when - now < timedelta(minutes=90):
                return False
            comp, = event['competitions']
            if len(comp['competitors']) != 2:
                return False
            sides = {p['homeAway']: p['team']['abbreviation'] for p in comp['competitors']}
            rows.append({'game_id': str(event['id']), 'season': season, 'week': week + 1,
                         'game_type': 'REG', 'home_team': sides['home'], 'away_team': sides['away'],
                         'gameday': when.date().isoformat()})
        except (KeyError, TypeError, ValueError):
            return False
    if not rows or len({r['game_id'] for r in rows}) != len(rows):
        return False
    verified = scoreboard_kickoffs(rows, feed, now)
    return len(verified) == len(rows) and all(k <= now + timedelta(days=7) for k in verified.values())


def main():
    try:
        live = json.loads(Path('data/live-v2.json').read_text())
        feed = json.loads(Path('data/espn-scoreboard-backup.json').read_text())
        now = datetime.now(timezone.utc)
        if next_week_due(live, feed, now):
            print('Fresh scoreboard has the next NFL week; forecast rollover is due')
            return 0
        changed = changed_games(live, feed, now)
    except (OSError, ValueError, TypeError, AttributeError):
        changed = []
    print('Future verified schedule changes:', ', '.join(changed) if changed else 'none')
    return 0 if changed else 1


if __name__ == '__main__':
    raise SystemExit(main())
