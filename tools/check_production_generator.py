#!/usr/bin/env python3
"""Inspect the actual v2 forecast workflow; report configuration, not a live run."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/publish-v2.yml"
# These are the real production entry points, in required execution order.
COMMANDS = (
    ("live/generate.py", "python -m live.generate"),
    ("live/player_research.py", "python -m live.player_research"),
    ("live/validate_props.py", "python -m live.validate_props"),
    ("live/simulate.py", "python -m live.simulate"),
    ("live/validate_published.py", "python -m live.validate_published"),
    ("scripts/publish_with_retry.sh", "bash scripts/publish_with_retry.sh origin main"),
)


def inspect(root=ROOT):
    missing = [path for path, _ in COMMANDS if not (root / path).is_file()]
    workflow = root / WORKFLOW
    try:
        source = workflow.read_text(encoding="utf-8")
    except OSError:
        source = ""
        missing.append(WORKFLOW)
    cursor = 0
    for _, command in COMMANDS:
        # Require actual run/indented shell command, never a comment or a
        # markdown mention. Check order so validation precedes publication.
        match = re.search(r"(?m)^\s*(?:run:\s*)?" + re.escape(command) + r"\s*$", source[cursor:])
        if not match:
            missing.append("workflow command/order: " + command)
        else:
            cursor += match.end()
    scheduling = bool(re.search(r"(?m)^  schedule:\s*$", source) and re.search(r"(?m)^\s*- cron:",source))
    return {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "production_generator_connected": not missing,
        "automatic_forecast_refresh_configured": scheduling and not missing,
        "missing_components": missing,
        "note": "Static workflow inspection only. Does not establish that a scheduled job ran or published fresh data.",
    }


def main():
    report = inspect()
    print(json.dumps(report, indent=2))
    return 0 if report["automatic_forecast_refresh_configured"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
