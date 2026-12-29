# Connected NFL scores, opportunity and player projections — December 28, 2026

Research only. No live score, player, ML, odds, or lock changes.

## Prototype

The incumbent calculates team scores and individual player means using separate models with bounded game-script/team-score adjustments. The connected candidate instead samples **one shared team-game scenario**. From prior 12 completed games, half offensive-drive history and half opposing-defense drive history, it samples each side's possessions with shared pace noise and each drive's actual historically observed points, pass attempts, completions, passing yards, rushing attempts, rushing yards and offensive touchdown counts. Opponent-side scoring events contribute to the appropriate team score. It allocates player participation using the last five prior appearances on that team, normalized with an explicit other-player bucket, using only players observed within the previous two football weeks. Players must have at least three prior appearances. It allocates scored passing touchdowns only among completed passes; rushing touchdowns only among rushing attempts. Receiving completions, yards and touchdowns are tied to the same passing totals. The receiving-target budget includes untargeted passes in the other bucket approximation; it is not verified individual actual target matching.

Each simulation conserves the team opportunity and touchdown totals. Yard distributions are fractional allocations of the integer team yardage and should not yet be used for pricing individual or joint probabilities. The model does not yet play drives in chronological scoreboard order or implement a separate overtime resolver. Historical drive point outcomes are real observed scoring events, including defensive and special-teams points when assigned to an opposing drive.

## Evaluation

- Prior-week information only, 2021–23 warm-up; 2024–26 held-out games through Week 16, using NFLverse game/play data. Invalid or incomplete games are excluded using final score reconciliation and drive ownership checks.
- Ten thousand draws per game. Baseline is a transparent own/opponent points-per-game proxy and player prior-appearance means, not a reimplementation of deployed Regular or ML. Fixed 50/50 blend is predetermined. No holdout optimization.
- Player accuracy is conditional on observed opportunities; inactive player/first-start availability and exact projected rosters are not reconstructed. No production promotion may be inferred from these comparisons.
- Additional counterfactual on exact official saved DraftKings lines: match game ID, unique roster name and exact PBP actual. Compare unchanged Regular and ML predictions to the fixed half of the connected-minus-proxy delta, or full connected center. This residual replay is not an original frozen model prediction or a fully faithful production blend. Pushes are separate; no odds are fabricated. New same-game multi-leg probability estimates remain unvalidated.
- A follow-up should compare prospective, frozen exact incumbent and connected forecasts, enforce current game script and starter identity, add weather and position group context, and score probability calibration and joint events rather than assume better correlations establish betting value.

## Reproduce

Free nflverse data: https://github.com/nflverse/nflverse-data/releases/tag/pbp (CC BY 4.0), player IDs: https://github.com/nflverse/nflverse-data/releases/tag/players. Download 2021–2026 play-by-play parquet files as `2021.parquet` etc. and `players.csv` into a local data directory. From the repo root, with NumPy, pandas, and pyarrow installed:

```sh
python -m unittest discover -s tests -p test_nfl_connected_game_study.py -v
python tools/nfl_connected_game_study.py --data /path/to/pbp --roster /path/to/players.csv --out /tmp/connected-result.json
```

The report contains exact denominators, scores and exclusions.
