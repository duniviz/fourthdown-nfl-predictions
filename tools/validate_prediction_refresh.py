#!/usr/bin/env python3
"""Read-only readiness and coherence check for the actual production v2 feeds."""
import json
from datetime import datetime, timezone
from pathlib import Path

from tools.check_production_generator import inspect, ROOT
from live.validate_published import validate, validate_game_simulations

FILES = ("live-v2.json", "simulations.json", "player-research.json")


def report(root=ROOT):
    wiring = inspect(root)
    result = {"checked_at_utc": datetime.now(timezone.utc).isoformat(),
              "automatic_forecast_refresh_configured": wiring["automatic_forecast_refresh_configured"],
              "published_feeds_coherent": False, "files": {}, "blockers": list(wiring["missing_components"])}
    if not wiring["automatic_forecast_refresh_configured"] and not wiring["missing_components"]:
        result["blockers"].append("Forecast schedule is not configured")
    feeds = {}
    for name in FILES:
        try:
            data = json.loads((root / "data" / name).read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not data:
                raise ValueError("empty or invalid top-level data")
            feeds[name] = data
            result["files"][name] = "valid_json"
        except (OSError, ValueError) as exc:
            result["files"][name] = "missing_or_invalid"
            result["blockers"].append(f"{name}: {type(exc).__name__}")
    if len(feeds) == len(FILES):
        forecast, sims, players = (feeds[name] for name in FILES)
        try:
            games = validate_game_simulations(forecast, sims)
            if (forecast.get("season"),forecast.get("week")) != (players.get("season"),players.get("week")):
                raise ValueError("Player and game forecasts target different slates")
            markets = validate(players, sims)
            result.update(published_feeds_coherent=True, game_count=games, player_market_count=markets,
                          forecast_generated_at_utc=forecast.get("generated_at_utc"))
        except (ValueError, TypeError, KeyError) as exc:
            result["blockers"].append(str(exc))
    result["note"] = "Configuration and current feed consistency only; inspect workflow receipts and kickoff windows for refresh freshness."
    return result


def main():
    result = report()
    print(json.dumps(result, indent=2))
    return 0 if result["automatic_forecast_refresh_configured"] and result["published_feeds_coherent"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
