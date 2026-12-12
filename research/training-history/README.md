# Does more training history help FourthDown?

**Recommendation: keep the current training windows.** Do not delete old
results. Scores and play styles change; retaining old labels and reducing
their weight is a different choice from requiring equal weighting.
College models already apply a seven-season half-life to training-label
weights. Shorter NFL and college windows did not show a repeatable gain.

## NFL team scoring
Week-by-week replay on the existing production Ridge scorer, with 1,041
graded matchups (1,038 decisions and 3 ties) from 2022 through partial 2026.
Regular and rotating card candidates are not interchangeable with Ridge;
the 2016 baseline here refers to the training window of this scorer.
The Week 14 2026 output matched the unmodified production fitter.

| Training history | Correct winners / 1,038 | Avg. margin error | Avg. total error | Official DK spread / 30 | Official DK total / 30 |
|---|---:|---:|---:|---:|---:|
| Since 2016 (current) | 647 | 10.052 | 10.603 | 10 | 13 |
| Last 5 seasons | 651 | 10.062 | 10.631 | 11 | 12 |
| Last 10 seasons | 649 | 10.038 | 10.595 | 10 | 13 |
| Since 1999 | 642 | 10.054 | 10.563 | 11 | 13 |

Five/ten-season windows include earlier weeks of the current season as well
as the specified number of prior seasons. Scores are paired and chronologically
held out. The 30 official line pairs per market join by game, exact kickoff and
teams with valid pre-kickoff quote and capture timestamps. They are a small
retrospective comparison, not evidence of a durable market advantage.

## NFL player yardage
For the same three yardage markets the portable Ridge fit uses, evaluate
14,503 paired player-game-market rows from 2022 through partial 2026. The
1999+ window had 0.07 yards less passing error overall but 0.11 yards more
in 2026. Receiving and rushing errors increased overall. The five-year
window worsened all three in 2026. The ten-year and 2016 windows are
identical in 2026 by design. These are yardage errors, not prop hit rates.

## College football
The existing 2001+ weighted window beat both shorter windows on the 2026
season-forward replay: **554/774** versus 549 for five years and 550 for ten.
Retesting after adding completed 2026 games before each new four-week block
gave 392/559 vs 390 and 388. Those are replays of overlapping 2026 games,
not independent evidence. Some shorter labels slightly reduced average
score error but did not improve recent winner picks. See the
[FBS study and reproduction notes](fbs/README.md).

## Men's basketball
On paired winner decisions from 2024 through partial 2026–27, the five-year
window missed 40 more winners than the full 1985+ window (19,011 common
decisions). The ten-year window missed 29 more (19,006). The latest season
accounted for 24 and 20 of the respective deficits. Cutting older labels
while keeping pregame features intact was not beneficial. The two college
studies do not claim verified DraftKings market superiority.

## Reproduce
From the repository root with the project's backtest requirements installed:

```sh
W=$(mktemp -d)
curl -fsSL https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv -o "$W/games.csv"
python research/training-history/nfl/replay_game_ridge.py --repo . --games "$W/games.csv" --output "$W/nfl-game.json"
PYTHONPATH=. python research/training-history/ncaam/ncaam_training_window_study.py --output "$W/ncaam.json"
PYTHONPATH=.:research/training-history/ncaam python -m unittest -v test_ncaam_training_window_study
```

The archived reports separate training rows and held-out samples. Upstream data
can be corrected later, so source bytes and model versions matter for exact
reproduction. No output is used by live workflows.

For the yardage archive-size replay, reuse the same `$W/games.csv` and fetch
the historical NFLverse player-season files:

```sh
for y in $(seq 1999 2015); do
  curl -fsSL "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_$y.csv" \
    -o "$W/stats_player_week_$y.csv"
done
(cd "$W" && sha256sum -c "$OLDPWD/research/training-history/nfl/inputs-sha256.txt")
PYTHONPATH=. python research/training-history/nfl/replay_player_yards.py --input "$W" --output "$W/nfl-player-yardage.json"
PYTHONPATH=.:research/training-history/nfl python -m unittest -v test_replay_player_yards
```

The yardage replay uses the 2016–26 archive snapshot already in the repo
(SHA-256 `a130acec975b7946e62368c42d5dcc92bfd03872548c20d43b38a8aabaa2c03b`).
Older features are generated from earlier weeks only. The replay applies the
same historical qualification cap as the deployed Ridge family; it does not
reconstruct target-week inactives or evaluate selection of live prop cards.
