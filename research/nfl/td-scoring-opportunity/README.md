# NFL touchdown scoring opportunities (Dec 27 2026)

Research only; no production forecast, score, simulation, grading, or lock edits.

## Summary

75,728 reconstructed player-market rows, 1,216 unique players, 2018–2026. Prior completed weeks only. Model fit on seasons before evaluation season; 2024 validation and fixed model specifications, 2025–26 chronological holdouts. The 2026 sample ends at the public data snapshot.

- **Anytime TD**: distinct scorer from PBP touchdown events; QB passing TDs do not make them a scorer. Returns/other scored TDs count if recorded for a skill-position player. Baseline is the published rushing+receiving rate Poisson approximation (unadjusted proxy); direct event probability modestly improves Brier, but the mean count forecast gets worse.
- **Receiving/rushing TDs**: red-zone and inside-five opportunities, team/positional scoring and defense allowances lower Brier in 2025–26, while count accuracy (MAE) worsens. No production change.
- **Passing TDs**: fixed half-overlay of extended Poisson and logistic models improves both count MAE (2025 0.986 to 0.978; 2026 0.944 to 0.937) and event Brier (2025 0.189139 to 0.188350; 2026 0.181633 to 0.179598). For 2+ passing TDs, direct extended logistic improves Brier from 0.249740 to 0.241416 in 2025 (422 forecasts) and 0.234860 to 0.230274 in 2026 (335). Classification at 50% increased from 222 to 234, and 202 to 205 respectively. This is a fixed hypothetical 1.5 TD threshold, NOT DK betting hit rate.
- **Offensive team TD count**: average a team's last-five TDs and opponent's last-five offensive TDs allowed. Average absolute miss improved from 1.150 to 1.091 (512 team games in 2024), 1.179 to 1.124 (512 in 2025), 1.240 to 1.145 (428 in 2026). The comparison baseline is offense-only prior mean, not an existing live team touchdown market. Defensive/special teams scores excluded, the passing and receiving touchdown of a single play count once.

## Provenance and limitations

The live Regular TD core formula uses recent volume, rate shrinkage, current-season workload and mean count. Our same-formula proxy does **not** recreate production team volume allocation, verified starters, injury adjustments, game script, and calibration. Actual observed-active QB/RB/WR/TE player rows form the conditional evaluation universe. Inactive/absent players are not assumed to have scored zero, so these results are conditional on playing; there is no claim that active status was confirmed prospectively. Features never use current week opportunities, scores, or postgame outcomes. Both same-season and previous-season training use the latest public revised data, not preserved historical vintages.

On the inspected repository snapshot, the official pregame snapshot archive, player graded results, and DK pregame-lines each have zero TD markets. Player history has 815 TD projections (327 anytime, 36 passing, 165 rushing, 287 receiving) but all lack kickoff, forecast timestamp, DK line/quote time. DK line history has TD quotes, but no verified same-forecast pregame pair. The separate expanded Parlay Lab snapshot carries six frozen prospective anytime-TD quote legs across two Week 16 not-yet-final games (TEN–LV and SF–KC), not finalized historical observations and not comprehensive player market coverage. Do not count no-line/zero archives as losses or use unstamped prices to calculate ROI. The reported Brier score and threshold classification compare forecasts to actual events only. Brier is lower-is-better; count MAE and calibration bins are also reported in the JSON. Accuracy at a 50% cutoff for rare events is not a proxy for profitability.

Recommend prospective frozen comparison of QB 2+ passing TD direct probability and team offensive TD count challenger before a production switch; exact saved pregame line/quote, model identity and confirmed participation are needed. Count vs event predictions should not be conflated. No automatic promotion.

## Run

Free nflverse public datasets, pandas/pyarrow, numpy, scikit-learn. Use same dated source snapshot if possible; data files can be revised.

```sh
W=$(mktemp -d)
SRC=https://github.com/nflverse/nflverse-data/releases/download
curl -fsSL "$SRC/schedules/games.parquet" -o "$W/schedule.parquet"
for y in $(seq 2018 2026); do
  curl -fsSL "$SRC/stats_player/stats_player_week_$y.parquet" -o "$W/player-$y.parquet"
  curl -fsSL "$SRC/pbp/play_by_play_$y.parquet" -o "$W/pbp-$y.parquet"
done
D=research/nfl/td-scoring-opportunity
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python "$D/study.py" --player-dir "$W" --pbp-dir "$W" --output "$W/results.json"
(cd "$D" && python -m unittest -v test_study)
```

[Full report JSON](../../../lab/data/nfl-td-scoring-opportunity-2026-12-27.json).
