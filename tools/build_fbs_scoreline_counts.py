"""Build a static display-only scoreline prior from complete 2016–25 FBS games."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path

from college import project as fbs

FIRST, LAST = 2016, 2025
SEASONS = tuple(range(FIRST, LAST + 1))
DEFAULT = Path("assets/fd-fbs-scoreline-counts.json")
ESPN_BOWLS = (
    "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard"
    "?groups=80&limit=300&dates={month}&seasontype=3"
)


def historical_bowls(raw, year, fbs_ids):
    """Only official final postseason scores for teams in that year's FBS schedule."""
    events = json.loads(raw)["events"]
    for event in events:
        season = event.get("season", {})
        if season.get("year") != year or season.get("type") != 3:
            continue
        if len(event.get("competitions", [])) != 1:
            continue
        comp = event["competitions"][0]
        status = comp.get("status", {}).get("type", {})
        if status.get("completed") is not True or status.get("state") != "post" or not status.get("name", "").startswith("STATUS_FINAL"):
            continue
        sides = comp.get("competitors", [])
        if len(sides) != 2 or {s.get("homeAway") for s in sides} != {"home", "away"}:
            continue
        ids = [str(s.get("team", {}).get("id", "")) for s in sides]
        if len(set(ids)) != 2 or not all(x in fbs_ids for x in ids):
            continue
        scores = [fbs.number(s.get("score")) for s in sides]
        if not all(x is not None and 0 <= x <= 200 and x.is_integer() for x in scores):
            continue
        ident = str(event.get("id", ""))
        if not ident.isdecimal() or str(comp.get("id", "")) != ident:
            continue
        yield ident, tuple(sorted(map(int, scores)))



def build(raw_by_year, read_bowls):
    points, pairs, games_by_year, input_hashes, bowl_hashes, supplementary = Counter(), Counter(), {}, {}, {}, {}
    seen = {}
    def add(ident, lo, hi):
        seen[ident] = (lo, hi)
        pairs[lo, hi] += 1
        points.update((lo, hi))
    for year in SEASONS:
        raw = raw_by_year[year]
        input_hashes[year] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        dec = [
            game
            for game in fbs.load_games(raw, year)
            if game.scores is not None and (game.stage == "regular" or fbs.postseason(game))
        ]
        # Fail loudly instead of baking in a partial or empty historical season.
        if len(dec) < 400:
            raise ValueError(f"Incomplete FBS history for {year}: {len(dec)} games")
        for game in dec:
            if game.id in seen:
                raise ValueError(f"Repeated game id {game.id} in historical schedules")
            add(game.id, *sorted(map(int, game.scores)))
        supplementary[year] = 0
        if not any(fbs.postseason(g) for g in dec):
            raw_bowls = read_bowls(year)
            bowl_hashes[year] = hashlib.sha256(raw_bowls.encode("utf-8")).hexdigest()
            fbs_ids = {tid for game in dec for tid in (game.home_id, game.away_id)}
            for ident, pair in historical_bowls(raw_bowls, year, fbs_ids):
                if ident in seen:
                    if seen[ident] != pair:
                        raise ValueError(f"Conflicting postseason scores for {ident}")
                    continue
                add(ident, *pair)
                supplementary[year] += 1
            if supplementary[year] < 20:
                raise ValueError(f"Incomplete postseason data for {year}: {supplementary[year]} finals")
        games_by_year[year] = len(dec) + supplementary[year]
    return {
        "firstSeason": FIRST, "lastSeason": LAST, "games": len(seen),
        "gamesBySeason": games_by_year, "source": fbs.SCHEDULE,
        "supplementSource": ESPN_BOWLS, "supplementGamesBySeason": supplementary,
        "sha256Utf8": input_hashes, "supplementSha256Utf8": bowl_hashes,
        "points": dict(sorted(points.items())),
        "pairs": [[lo, hi, n] for (lo, hi), n in sorted(pairs.items())],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, help="Optional cached schedule CSVs named schYEAR.")
    parser.add_argument("--bowls-dir", type=Path, help="Optional ESPN files named espn-month-YYYYMM.json.")
    parser.add_argument("--output", type=Path, default=DEFAULT)
    args = parser.parse_args()

    def read(year):
        return ((args.input_dir / f"sch{year}").read_text(encoding="utf-8-sig")
                if args.input_dir else fbs.get(fbs.SCHEDULE.format(season=year)))

    def read_bowls(year):
        merged = []
        for month in (f"{year}12", f"{year + 1}01"):
            raw = ((args.bowls_dir / f"espn-month-{month}.json").read_text(encoding="utf-8-sig")
                   if args.bowls_dir else fbs.get(ESPN_BOWLS.format(month=month)))
            events = json.loads(raw)["events"]
            if len(events) >= 300:
                raise ValueError(f"Truncated ESPN postseason history for {month}")
            merged.extend(events)
        return json.dumps({"events": merged}, separators=(",", ":"), sort_keys=True)

    with ThreadPoolExecutor(max_workers=5) as pool:
        schedules = dict(zip(SEASONS, pool.map(read, SEASONS), strict=True))
        missing = [year for year, raw in schedules.items()
                   if not any(fbs.postseason(g) and g.scores is not None for g in fbs.load_games(raw, year))]
        bowls = dict(zip(missing, pool.map(read_bowls, missing), strict=True))
    out = build(schedules, bowls.__getitem__)
    args.output.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{out['games']} completed FBS games, {len(out['pairs'])} observed score pairs")


if __name__ == "__main__":
    main()
