"""Optional SportsDataverse pregame FBS possessions features."""
import csv
import gzip
import io
import zlib
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from statistics import mean
from urllib.request import urlopen

URL = ("https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
       "espn_cfb_drives/drives_{season}.csv")
FIELDS = {"game_id", "team_id", "drive_id", "start_period", "offensive_plays"}
PACE_START = 2014
PACE_WIDTH = 12


def parse_drives(raw, games):
    reader = csv.DictReader(io.StringIO(raw))
    if not FIELDS.issubset(reader.fieldnames or []) or len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError("Unverified drive CSV schema")
    seen = {}
    ambiguous = set()
    for row in reader:
        gid, tid, did = (row[k] for k in ("game_id", "team_id", "drive_id"))
        if gid not in games:
            continue
        if tid not in games[gid] or not did or not did.isdecimal():
            ambiguous.add(gid)
            continue
        # ESPN can omit offensive plays for non-offensive/empty drives.
        period, plays = row["start_period"], row["offensive_plays"]
        if period is None or plays is None:
            ambiguous.add(gid)
            continue
        period = int(period) if period.isdecimal() else 0
        plays = int(plays) if plays.isdecimal() else 0
        key = gid, did
        signature = tid, period, plays
        if key in seen and seen[key] != signature:
            ambiguous.add(gid)
        seen[key] = signature
    valid = defaultdict(lambda: defaultdict(list))
    for (gid, _), (tid, period, plays) in seen.items():
        if gid not in ambiguous and 1 <= period <= 4 and 1 <= plays <= 30:
            valid[gid][tid].append(plays)
    return dict(valid)


def load_drives(games, now, final_guard, current):
    by_year = defaultdict(dict)
    for game in games:
        if game.scores is not None and game.time + final_guard <= now and game.season >= PACE_START:
            by_year[game.season][game.id] = {game.home_id, game.away_id}

    def fetch(item):
        season, schedule = item
        for ext in (("", ".gz") if season == current else (".gz", "")):
            try:
                url = URL.format(season=season) + ext
                with urlopen(url, timeout=15) as response:
                    raw = response.read(12_000_001)
                if len(raw) > 12_000_000:
                    raise ValueError("Drive data exceeds size limit")
                if ext:
                    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
                        raw = gz.read(24_000_001)
                if len(raw) > 24_000_000:
                    raise ValueError("Drive data exceeds decompressed size limit")
                parsed = parse_drives(raw.decode("utf-8-sig"), schedule)
                if parsed:
                    return season, parsed
            except (OSError, EOFError, ValueError, zlib.error, csv.Error) as exc:
                print(f"FBS drive data unavailable for {season}{ext} ({type(exc).__name__})")
        return season, {}

    gathered = {}
    seasons = set()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for season, parsed in pool.map(fetch, sorted(by_year.items(), reverse=True)):
            if parsed:
                gathered.update(parsed)
                seasons.add(season)
    return gathered, seasons


def extend(rows, pace):
    return [(g, [*x, *pace.get(g.id, (0,) * PACE_WIDTH), int(g.id in pace)], reg)
            for g, x, reg in rows]


def pace_by_game(games, drives, now, final_guard):
    # Only complete FBS-v-FBS schedule rows enter team histories, after the
    # production eight-hour guard. Both teams' drive feeds must be usable.
    recent = defaultdict(lambda: deque(maxlen=8))
    order = sorted(games, key=lambda g:(g.time, g.id))
    complete = [g for g in order if g.scores is not None and g.time + final_guard <= now]
    result = {}
    j = 0
    for game in order:
        while j < len(complete) and complete[j].time + final_guard <= game.time:
            prev = complete[j]
            h, a = prev.home_id, prev.away_id
            d = drives.get(prev.id, {})
            for team, opp in ((h, a), (a, h)):
                tl, ol = d.get(team, []), d.get(opp, [])
                if 7 <= len(tl) <= 25 and 7 <= len(ol) <= 25 and 35 <= sum(tl) <= 130 and 35 <= sum(ol) <= 130:
                    recent[(prev.season, team)].append((prev.season, len(tl), len(ol), sum(tl), sum(ol)))
            j += 1
        sides = []
        count = []
        for team in (game.home_id, game.away_id):
            hist = recent[(game.season, team)]
            count.append(len(hist))
            weights = [0.9**i for i in range(len(hist))]
            for column, prior in ((1, 12), (2, 12), (3, 67), (4, 67)):
                sides.append((3*prior+sum(w*r[column] for w,r in zip(weights,reversed(hist))))/(3+sum(weights)))
            sides.append(min(len(hist),8))
        if min(count) >= 2:
            sides += [mean((sides[0],sides[1],sides[5],sides[6])),mean((sides[2],sides[3],sides[7],sides[8]))]
            result[game.id] = sides
    return result



def ineligible_reason(game, games, drives, signals, now, final_guard):
    for team in (game.home_id, game.away_id):
        recent = sorted((prev for prev in games if prev.season == game.season
                         and prev.scores is not None and prev.time + final_guard <= min(now, game.time)
                         and team in (prev.home_id, prev.away_id)), key=lambda g: (g.time, g.id))[-8:]
        if len(recent) < 2:
            return "pace_cold_start"
        for prev in recent:
            sides = drives.get(prev.id, {})
            if not sides.get(prev.home_id) or not sides.get(prev.away_id):
                return "pace_history_unverified"
    if game.id not in signals:
        return "pace_history_insufficient"
    return None

