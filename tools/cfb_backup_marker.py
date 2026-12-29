"""Only a fresh explicit marker can request the guarded CFB workflow."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from live.parlay_budget import hold


def eligible(marker, now):
    if hold(now):
        return False
    if not isinstance(marker, dict) or type(marker.get("schema")) is not int or marker["schema"] != 1:
        return False
    stamp = marker.get("requested_at_utc")
    reason = marker.get("reason")
    if not isinstance(stamp, str) or not isinstance(reason, str) or not reason.strip():
        return False
    try:
        requested = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return False
    if requested.tzinfo is None or now.tzinfo is None:
        return False
    return timedelta(0) <= now - requested <= timedelta(minutes=15)


def main():
    try:
        marker = json.loads(Path(".github/triggers/ncaaf-refresh.json").read_text())
        ready = eligible(marker, datetime.now(timezone.utc))
    except (OSError, ValueError):
        ready = False
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
        fh.write("eligible=" + str(ready).lower() + "\n")
    print("Fresh backup marker accepted" if ready else "No fresh backup marker; skipping")


if __name__ == "__main__":
    main()
