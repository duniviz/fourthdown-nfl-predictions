"""Refresh game-specific QB/RB/WR/TE starter candidates from ESPN depth charts.

Rank-one depth-chart roles are projections, not game-day confirmations. Official
team-confirmed records already in verified-starters.json always take precedence.
"""
import json
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

FEED = Path("data/verified-starters.json")
FORECAST = Path("data/live-v2.json")
POSITIONS = {"QB": 1, "RB": 2, "WR": 3, "TE": 1}


def fetch_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "FOURTHDOWN starter refresh"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def fetch_espn_teams():
    url = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams?limit=32"
    payload = fetch_json(url)
    result = {}

    def walk(node):
        if isinstance(node, dict):
            team = node.get("team") if isinstance(node.get("team"), dict) else node
            abbreviation = str(team.get("abbreviation") or "").upper()
            team_id = str(team.get("id") or "")
            if abbreviation and team_id.isdigit():
                result[abbreviation] = team_id
            for value in node.values():
                if isinstance(value, (dict, list)):
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(payload)
    return result


def resolve_espn_team_id(team, espn_teams):
    """Map forecast abbreviations to ESPN while retaining forecast codes in output."""
    aliases = {"WAS": "WSH", "WSH": "WAS", "LA": "LAR", "LAR": "LA", "JAC": "JAX", "JAX": "JAC"}
    return espn_teams.get(team) or espn_teams.get(aliases.get(team, ""))


def fetch_depth_chart(team_id):
    url = f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{team_id}/depthcharts"
    return fetch_json(url), url


def position_code(node, inherited=""):
    if not isinstance(node, dict):
        return inherited
    nested = node.get("position")
    if isinstance(nested, dict):
        nested_code = position_code(nested)
        if nested_code:
            return nested_code
    candidates = [
        node.get("abbreviation"), node.get("position"),
        node.get("id"), node.get("name"), node.get("shortName"),
    ]
    aliases = {
        "QUARTERBACK": "QB", "RUNNING BACK": "RB", "HALFBACK": "RB",
        "WIDE RECEIVER": "WR", "FLANKER": "WR", "SPLIT END": "WR",
        "TIGHT END": "TE",
    }
    for value in candidates:
        value = str(value or "").strip().upper()
        if value in POSITIONS:
            return value
        if value in aliases:
            return aliases[value]
    return inherited


def collect_depth_entries(payload):
    found = {key: [] for key in POSITIONS}

    def walk(node, current=""):
        if isinstance(node, dict):
            pos = position_code(node, current)
            athletes = node.get("athletes")
            if isinstance(athletes, list) and pos in POSITIONS:
                for chart_order, item in enumerate(athletes, 1):
                    if not isinstance(item, dict):
                        continue
                    athlete = item.get("athlete") if isinstance(item.get("athlete"), dict) else item
                    name = str(athlete.get("displayName") or athlete.get("fullName") or athlete.get("name") or "").strip()
                    rank = item.get("rank", athlete.get("rank", chart_order))
                    try:
                        rank = int(rank)
                    except (TypeError, ValueError):
                        rank = chart_order
                    if name:
                        athlete_id = str(athlete.get('id') or '').strip()
                        found[pos].append((rank, name, athlete_id if athlete_id.isdigit() else ''))
            for key, value in node.items():
                if key == "athletes":
                    continue
                if isinstance(value, (dict, list)):
                    child_position = position_code({"name": key}, pos)
                    walk(value, child_position)
        elif isinstance(node, list):
            for value in node:
                walk(value, current)

    walk(payload)
    result = {}
    for pos, limit in POSITIONS.items():
        grouped = {}
        for rank, name, athlete_id in found[pos]:
            key = (rank, name)
            if key not in grouped: grouped[key] = set()
            if athlete_id: grouped[key].add(athlete_id)
        ordered = sorted(grouped, key=lambda row: (row[0], row[1].casefold()))
        result[pos] = [{"depth_rank": rank, "player": name, "espn_athlete_id": next(iter(grouped[(rank, name)])) if len(grouped[(rank, name)]) == 1 else None}
                       for rank, name in ordered if 1 <= rank <= limit]
    return result


def collect_depth_rows(payload):
    """Legacy name-only consumer retained; source athlete IDs remain in entries."""
    return {pos: [entry['player'] for entry in rows] for pos, rows in collect_depth_entries(payload).items()}


def main():
    forecast = json.loads(FORECAST.read_text(encoding="utf-8"))
    games = forecast.get("games", [])
    season = int(forecast["season"])
    week = int(forecast["week"])
    now = datetime.now(timezone.utc)
    upcoming = []
    for game in games:
        try:
            kickoff = datetime.fromisoformat(str(game["kickoff_utc"]).replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError):
            continue
        if kickoff > now + timedelta(minutes=15):
            upcoming.append(game)

    payload = json.loads(FEED.read_text(encoding="utf-8")) if FEED.exists() else {"schema_version": 1, "starters": []}
    # Preserve the last captured roles at and after the pregame freeze.
    records = list(payload.get("starters", []))
    added = 0
    updated = 0
    try:
        espn_teams = fetch_espn_teams()
    except Exception as exc:
        print(f"ESPN team directory unavailable; preserving existing starter feed: {exc}")
        return

    for game in upcoming:
        for team in (str(game.get("home") or "").upper(), str(game.get("away") or "").upper()):
            if not team:
                continue
            team_id = resolve_espn_team_id(team, espn_teams)
            if not team_id:
                print(f"No ESPN team ID found for {team}; preserving existing depth chart rows")
                continue
            try:
                chart, source_url = fetch_depth_chart(team_id)
                positions = collect_depth_entries(chart)
                observed = datetime.now(timezone.utc)
                kickoff = datetime.fromisoformat(str(game['kickoff_utc']).replace('Z', '+00:00'))
                if kickoff <= observed + timedelta(minutes=15):
                    print(f'Pregame freeze reached for {team}; retaining previous roles')
                    continue
            except Exception as exc:
                print(f"Depth chart unavailable for {team}: {exc}")
                continue
            for position, names in positions.items():
                if not names:
                    # Keep the last known chart rows when this response omits a group.
                    continue
                # Keep official game-specific confirmations as the authority.
                if any(row.get("game_id") == game.get("game_id") and row.get("team") == team
                       and row.get("position") == position and row.get("status") == "confirmed"
                       for row in records):
                    continue
                # Replace only this successfully read position group; failed or
                # missing groups retain their previous projected rows.
                records = [
                    row for row in records
                    if not (row.get("status") == "projected"
                            and row.get("game_id") == game.get("game_id")
                            and row.get("team") == team
                            and row.get("position") == position)
                ]
                for entry in names:
                    rank, player = entry['depth_rank'], entry['player']
                    records.append({
                        "season": season, "week": week, "game_id": game["game_id"],
                        "team": team, "player": player, "position": position,
                        "status": "projected", "depth_rank": rank,
                        "source": "ESPN depth chart",
                        "source_url": source_url,
                        "observed_at_utc": observed.isoformat(),
                        "kickoff_utc": game["kickoff_utc"],
                        "espn_athlete_id": entry["espn_athlete_id"],
                        "espn_team_id": str(team_id),
                    })
                    added += 1
            print(f"Read {team} depth chart: " + ", ".join(
                f"{pos}={len(positions[pos])}" for pos in POSITIONS
            ))

    payload["schema_version"] = max(1, int(payload.get("schema_version", 1)))
    payload["description"] = (
        "Game-specific QB, RB, WR, and TE roles. Official team announcements are confirmed; "
        "nightly ESPN depth chart entries are projected roles, not game-day confirmations."
    )
    payload["starters"] = records
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if not FEED.exists() or FEED.read_text(encoding="utf-8") != serialized:
        FEED.write_text(serialized, encoding="utf-8")
        updated = 1
    print(f"Starter feed saved={updated}; new projected depth rows={added}; upcoming games={len(upcoming)}")


if __name__ == "__main__":
    main()
