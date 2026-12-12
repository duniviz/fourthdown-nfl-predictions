# NFL matchup feature screens

Install the project backtest dependencies plus pandas. Run from the repository
root using open nflverse data (no API key). Published source files can be
revised; results in the December 12 report reflect inputs fetched that day.

```bash
D=research/nfl/matchup-feature-check
export NFL_MATCHUP_INPUT_DIR=$(mktemp -d)
cd "$NFL_MATCHUP_INPUT_DIR"
root=https://github.com/nflverse/nflverse-data/releases/download
curl -fsSL "$root/schedules/games.csv" -o games.csv
for y in 2022 2023 2024 2025 2026; do
  curl -fsSL "$root/pbp/play_by_play_${y}.csv.gz" -o "pbp$y.gz"
  curl -fsSL "$root/snap_counts/snap_counts_${y}.csv" -o "snaps$y.csv"
done
cd -
python "$D/study.py"
python "$D/touches.py"
```

Workload and continuity use only previous weeks, with a 36-hour separation
from the prior game. Prior participation is a proxy and not confirmation that
a player is inactive in the target game. The OL study fits a separate Ridge
research model; the frozen Regular comparison transfers its adjustment
without retraining the production models. The workload screen is not a test
of DraftKings prop hits.
