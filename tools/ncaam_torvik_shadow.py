"""Freeze and grade a research-only Torvik challenger beside official NCAAM locks."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import tempfile
from urllib.request import urlopen

from college import market_trial as trial
from college_basketball import project as mbb
from tools.ncaam_external_ratings import ARCHIVE, MAX_ARCHIVE_BYTES, read_bundle
from tools.ncaam_torvik_weight_study import snapshot
from tools.ncaa_opponent_study import Inputs, load_mbb

NAME = "torvik-ml-v1"
ROOT = Path("research/ncaa/live/college-basketball")
OUT = Path("lab/data/ncaam-torvik-shadow.json")


def valid_score(value):
    return (isinstance(value, list) and len(value) == 2
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in value))


def eligible(lock, tip, now, *, new=True):
    if not isinstance(lock, dict) or not valid_score(lock.get("models", {}).get("ml")):
        return False
    q = lock.get("quote") or {}
    at, seen, quoted = (trial.timestamp(s) for s in (lock.get("captured"), q.get("observed"), q.get("quoted")))
    return bool(tip and at and seen and quoted and q.get("event_id")
                and seen - trial.MAX_QUOTE_AGE <= quoted <= seen <= at <= now
                and tip - trial.LOCK_START <= seen <= at <= tip - trial.LOCK_END
                and (not new or now <= tip - trial.LOCK_END))


def same_lock(candidate, lock, tip):
    at = trial.timestamp(candidate.get("shadow_at"))
    return (at is not None and eligible(lock, tip, at)
            and candidate.get("lock_at") == lock.get("captured")
            and candidate.get("quote") == lock.get("quote")
            and candidate.get("incumbent") == lock["models"]["ml"]
            and valid_score(candidate.get("shadow")))


def torvik_features(game, ratings):
    from tools.ncaam_external_ratings import name_key
    found = snapshot(game, ratings)
    if not found:
        return None
    stamp, (margin, total), _ = found
    home, away = (ratings[(stamp, name_key(n))] for n in (game.home, game.away))
    neutral = margin - (0 if game.neutral else mbb.TRANK_HOME_EDGE)
    return [margin, total, (home[2]+away[2])/2,
            math.copysign(max(0., abs(neutral)-15), neutral), 1.]


def captures(official, saved, now):
    wanted = {}
    for game_id, record in official.items():
        tip = trial.timestamp(record.get("kickoff"))
        if record.get("final") is not None:
            continue
        for name, lock in record.get("markets", {}).items():
            key = game_id + "|" + name
            if name in trial.FIELDS and key not in saved and eligible(lock, tip, now):
                wanted.setdefault(game_id, {})[name] = lock
    return wanted


def preserve(official, saved, predictions, now):
    for game_id, targets in captures(official, saved, now).items():
        forecast = predictions.get(game_id)
        if not forecast:
            continue
        game, value = forecast
        record = official[game_id]
        if (game.scores is not None or game.date != trial.timestamp(record["kickoff"])
                or record.get("teams") != [game.home_id, game.away_id]):
            continue
        for name, lock in targets.items():
            saved[game_id+"|"+name] = {
                "kickoff": record["kickoff"], "teams": record["teams"],
                "lock_at": lock["captured"], "quote": deepcopy(lock["quote"]),
                "shadow_at": now.isoformat(), "incumbent": list(lock["models"]["ml"]),
                "shadow": list(value),
            }


def summarize(official, saved):
    summary = {name: dict(saved=0, paired=0, ml_hits=0, shadow_hits=0, pushes=0, no_pick=0) for name in trial.FIELDS}
    for key, frozen in saved.items():
        game_id, name = key.rsplit("|", 1)
        if name not in summary:
            continue
        record = official.get(game_id, {})
        lock = record.get("markets", {}).get(name)
        if (frozen.get("kickoff") != record.get("kickoff") or frozen.get("teams") != record.get("teams")
                or not same_lock(frozen, lock, trial.timestamp(record.get("kickoff")))):
            continue
        counts = summary[name]
        counts["saved"] += 1
        final = record.get("final")
        if not valid_score(final):
            continue
        h, a = final
        if name == "winner":
            actual, ref, index = h-a, 0, 0
        else:
            line = lock["quote"]["values"][0]
            index = int(name == "total")
            ref = line if index else -line
            actual = (h+a if index else h-a) - ref
        if not actual:
            counts["pushes"] += 1
            continue
        pred = [round(frozen[v][index]-ref, 6) for v in ("incumbent", "shadow")]
        if not all(pred):
            counts["no_pick"] += 1
            continue
        counts["paired"] += 1
        for label, guess in zip(("ml_hits", "shadow_hits"), pred):
            counts[label] += (guess > 0) == (actual > 0)
    return summary


def bundle(year, cache):
    path = cache / f"{year}.zip"
    if not path.is_file():
        with urlopen(ARCHIVE.format(year=year), timeout=10) as response:
            data = response.read(MAX_ARCHIVE_BYTES + 1)
        if len(data) > MAX_ARCHIVE_BYTES:
            raise ValueError("Torvik bundle too large")
        decoded = read_bundle(data)
        path.write_bytes(data)
        return decoded
    return read_bundle(path.read_bytes())


def candidate(now, season, wanted):
    cache = Path(tempfile.gettempdir()) / "fd-ncaam-torvik-archive-v1"
    cache.mkdir(exist_ok=True)
    with ThreadPoolExecutor(7) as pool:
        hist = pool.submit(load_mbb, Inputs(cache), season-1)
        live = pool.submit(mbb.get, mbb.SCHEDULE_URL.format(season=season))
        box = pool.submit(mbb.get, mbb.TEAM_BOX_URL.format(season=season))
        fresh = pool.submit(mbb.trank_inputs, season, now)
        years = range(max(2023, season-4), season)
        old = {y: pool.submit(bundle, y, cache) for y in years}
        games, advanced = hist.result()
        games += mbb.current_schedule(live.result(), season)
        advanced.update(mbb.current_box_advanced(box.result()))
        rates = {y: f.result() for y, f in old.items()}
        daily, _ = fresh.result()
    if not daily:
        return {}
    training, upcoming = [], []
    for game, x, regular in mbb.feature_rows(games, now, advanced):
        if game.scores is not None and game.date+mbb.GUARD <= now:
            extra = torvik_features(game, rates.get(game.season, {}))
            training.append((game, [*x, *(extra or (0.,)*5)], regular))
        elif game.id in wanted and now < game.date:
            extra = torvik_features(game, daily)
            if extra:
                upcoming.append((game, [*x, *extra], regular))
    if not upcoming:
        return {}
    return {g.id:(g, list(mbb.scores(p)[k] for k in ("home_margin", "total")))
            for (g, _, _),p in zip(upcoming, mbb.predict(mbb.fit(training), upcoming), strict=True)}


def main():
    clock = lambda: datetime.now(timezone.utc)
    now = clock()
    season = now.year + (now.month >= 9)
    official = trial.read(ROOT / f"{season}.json").get("records", {})
    prior = trial.read(OUT)
    saved = prior.get("records", {}) if prior.get("season") == season else {}
    wanted = captures(official, saved, now)
    if wanted:
        try:
            predictions = candidate(now, season, wanted)
            preserve(official, saved, predictions, clock())
        except (OSError, ValueError, KeyError) as err:
            print("NCAAM Torvik challenger unavailable:", type(err).__name__)
    result = {"model": NAME, "season": season, "records": saved, "markets": summarize(official, saved)}
    if result != prior:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        trial.write(OUT, result)
    print("NCAAM Torvik shadow:", result["markets"])


if __name__ == "__main__":
    main()
