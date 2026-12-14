# NFL game matchup signals
Both experiments used replayed prior-week forecasts, not evidence of what a
visitor saw on a live card. No feature earned promotion.

## Competitive early downs
The score-only Ridge control was compared with the same model plus EPA per
play (offense and defense) and actual pass rate while within seven points,
first/second down and quarters 1–3. Across 1,007 paired games (2022–26),
winner calls held at 633/1,005, margin error improved 10.015 to 9.978 and
total error improved 10.717 to 10.689. The same addition to an all-situation
play-by-play control cost seven winners (648→641) and worsened margin error
(9.926→9.934). Week-cluster uncertainty intervals include zero for all
error changes. Verified line pairs number 30 per market, in one season;
no improvement repeated across both baselines.

## Body clock and road turnaround
Use inferred home-market time zones, precise ET kickoff and prior away-game
status, not assumed flight itineraries. Exclude neutral games from the test.
Baseline is the same Ridge architecture with rest and division controls.
Adding kickoff body clock alone yielded 625 vs 630 winners on 1,010
decisions, while road-turnaround alone tied at 630. Both together fell to 627.
All three were flat against 30 verified DraftKings lines per market versus
the rest-control model; three tied final scores in 1,013 paired games.
Time-zone coverage concerns domestic designated-home games only.

## Reproduce
From the repository root, using the project backtest requirements:

```sh
D=research/matchup-signals/nfl
W=$(mktemp -d)
NFLVERSE=https://github.com/nflverse/nflverse-data/releases/download
curl -fsSL "$NFLVERSE/schedules/games.csv" -o "$W/games.csv"
mkdir -p "$W/pbp"
for y in $(seq 2016 2026); do
  curl -fsSL "$NFLVERSE/pbp/play_by_play_$y.parquet" -o "$W/pbp/$y.parquet"
done
python "$D/nfl_schedule_context.py" --games "$W/games.csv" --output "$W/travel.json"
python "$D/prepare_nfl_game_features.py" --repo . --games "$W/games.csv" --pbp "$W/pbp" --features "$W/baseline.json"
python "$D/neutral_efficiency.py" --games "$W/games.csv" --pbp "$W/pbp" --baseline-features "$W/baseline.json" --locks data/game-official-pregame-locks.json --output "$W/neutral.json"
PYTHONPATH="$D" python -m unittest -v test_nfl_schedule_context
```

Source fingerprints are in `source_sha256.txt` for the neutral-down
study. Line comparisons require official DraftKings status, both team
identities, exact kickoff, and confirmed pregame quote chronology.
