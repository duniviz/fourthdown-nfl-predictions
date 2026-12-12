# NFL metric-weight replay

Research only. All choices were selected on 2019–22, then tested on separate 2023–26 games with strictly earlier-week inputs. No live weights changed. Archived QB/injury/weather adjustments were not reconstructed.

- **Regular EPA core:** 225 combinations per market. The margin candidate gives offensive EPA 1.4x and defensive EPA 0.8x the current coefficients, with an eight- instead of four-week recency half-life. It got 526 vs 520 winners over 816 non-ties, but lost six winners in 2025. Its improvement in mean margin error (10.218 to 10.164) has a weekly-bootstrap delta range that crosses zero. On 30 usable saved Regular forecasts, applying only its EPA difference brought spreads from 11 to 15 hits and decreased winner hits from 20 to 19. The totals candidate improved line hits from 10 to 12 but had worse score error in 2025, 2026, and the 30-game saved-forecast overlay. Thirty exact DraftKings lines come from four week groups.
- **Game Ridge:** 43 designs using all 25 replayable columns grouped by metric/team, with the redundant QB and pass-EPA inputs tuned together. The separately selected margin version lost one winner and tied on spreads. The picked total version tied on over/under hits but had higher mean total error. This is a play-by-play research fitter, not the exact rotating live ML card.
- **Player yardage:** 20 designs using the six archived pregame columns. On 11,429 held-out forecasts, doubling the flexibility of the recent-volume feature for receiving reduced average error from 23.671 to 23.563 yards versus the two-feature formula, but only from 23.564 to 23.563 compared with giving the expanded model equal flexibility. No archived prop-line hit claims. No improvement to the current policy is recommended.

Ridge multipliers change regularization after standardization; scaling before normalization would be canceled. The drafted coefficients describe a research candidate, not a forecast published on the site.

## Reproduce

Install the project's backtest requirements and run from the repository root. The input fingerprints are recorded where available. Rolling source files can be corrected later.

```sh
D=research/nfl-metric-weights
W=$(mktemp -d)
ROOT=https://github.com/nflverse/nflverse-data/releases/download
mkdir -p "$W/pbp"
curl -fsSL "$ROOT/schedules/games.csv" -o "$W/games.csv"
for y in $(seq 2016 2026); do
    curl -fsSL "$ROOT/pbp/play_by_play_$y.parquet" -o "$W/pbp/$y.parquet"
done
LK=data/game-official-pregame-locks.json
python "$D/prepare_nfl_game_features.py" --repo . --games "$W/games.csv" --pbp "$W/pbp" --features "$W/baseline.json"
PYTHONPATH=. python "$D/regular_epa_weights.py" --games "$W/games.csv" --pbp "$W/pbp" --locks "$LK" --output "$W/regular.json"
python "$D/ml_metric_weights.py" --features "$W/baseline.json" --games "$W/games.csv" --locks "$LK" --output "$W/ml.json"
python "$D/player_metric_weights.py" --output "$W/player.json"
PYTHONPATH=".:$D" python -m unittest -v test_metric_weights
```
