"""One-off 2026 CFP capture guard. Keep the ordinary FBS scheduler unchanged."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import subprocess
import sys

from college import market_trial as trial

BOARD = Path("data/college-football.json")
ARCHIVE = Path("research/ncaa/live/college-football/2026.json")
GAMES = {
    "401874295": "2026-12-19T01:00:00+00:00",  # Indiana at BYU
    "401874296": "2026-12-19T17:00:00+00:00",  # Iowa at Tennessee
    "401874297": "2026-12-19T20:30:00+00:00",  # Boise State at Texas
    "401874298": "2026-12-20T00:30:00+00:00",  # Texas Tech at Miami
}
MIN_RUNWAY = timedelta(minutes=20)


def due(now, records):
    return next((ident for ident, stamp in GAMES.items()
                 if MIN_RUNWAY <= trial.timestamp(stamp) - now <= trial.LOCK_START
                 and (records.get(ident, {}).get("kickoff") != stamp
                      or not set(trial.FIELDS) <= records[ident].get("markets", {}).keys())), None)


def merge_one(original, proposed, target):
    result = deepcopy(original)
    old = original["records"].get(target)
    new = proposed["records"].get(target)
    if not new or new.get("kickoff") != GAMES[target]:
        return result
    if old and any(old.get(k) != new.get(k) for k in ("kickoff", "teams")):
        raise ValueError("Existing playoff archive identity differs")
    kickoff = trial.timestamp(new["kickoff"])
    record = deepcopy(old) if old else {
        "kickoff": new["kickoff"], "teams": new["teams"], "early": {}, "markets": {},
    }
    for market in trial.FIELDS:
        lock = new.get("markets", {}).get(market)
        if not lock or market in record["markets"]:
            continue
        quote = lock["quote"]
        captured = trial.timestamp(lock["captured"])
        observed = trial.timestamp(quote["observed"])
        quoted = trial.timestamp(quote["quoted"])
        if not (quote.get("event_id") and quoted and observed and captured
                and quoted <= observed <= captured
                and all(trial.LOCK_END <= kickoff - ts <= trial.LOCK_START
                        for ts in (observed, captured))):
            continue
        record["markets"][market] = lock
    if record["markets"]:
        result["records"][target] = record
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    original = json.loads(ARCHIVE.read_text())
    target = due(datetime.now(timezone.utc), original["records"])
    if args.probe:
        print(target or "")
        return
    if not target:
        print("No approved playoff capture due")
        return
    # A separate worktree keeps out-of-scope locks and forecast files off main.
    with TemporaryDirectory() as tmp:
        work = Path(tmp) / "work"
        subprocess.run(["git", "worktree", "add", "--quiet", "--detach", str(work), "HEAD"], check=True)
        try:
            shutil.copyfile(ARCHIVE, work / ARCHIVE)
            subprocess.run([sys.executable, "-m", "college.project", "--season", "2026", "--check-odds"],
                           cwd=work, check=True)
            staged = json.loads((work / ARCHIVE).read_text())
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", str(work)], check=True)
    filtered = merge_one(original, staged, target)
    if filtered == original:
        print(f"No additional verified DraftKings receipts available for {target}")
        return
    trial.write(ARCHIVE, filtered)
    board = json.loads(BOARD.read_text())
    board["market_trial"] = trial.summarize(filtered["records"])
    trial.write(BOARD, board)
    print(f"Verified playoff receipts for {target}: "
          f"{', '.join(filtered['records'][target]['markets'])}")


if __name__ == "__main__":
    main()
