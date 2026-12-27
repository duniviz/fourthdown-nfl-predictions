# NFL field goal scoring context (Dec 27 2026)

Research only, no live changes. A nested pooled home/away Ridge (alpha 100) is fit sequentially on prior completed weeks before each target week. No current-game outcome, kicker, weather, or market line enters features. Only fixed-dome venue category used, not actual retractable roof position. Prior team kicker identity is a continuity proxy. Non-TD drives reaching opponent 44 are rough scoring territory, not all valid FG attempts. Historical schedule lines grade candidates, while exact timestamp-matched official saved locks and grade rows compare retrospective residual overlays separately.

## Reproduce

Use pandas, pyarrow, numpy, scikit-learn. Free data is rolling, so later releases may revise historical inputs.

```sh
D=research/nfl/field-goal-context
W=$(mktemp -d)
SRC=https://github.com/nflverse/nflverse-data/releases/download
curl -fsSL "$SRC/schedules/games.parquet" -o "$W/schedule.parquet"
for y in $(seq 2018 2026); do
  curl -fsSL "$SRC/pbp/play_by_play_$y.parquet" -o "$W/pbp-$y.parquet"
done
cp data/game-official-pregame-locks.json data/game-official-results.json "$W/"
python "$D/study.py" --cache "$W" --output "$W/results.json"
(cd "$D" && python -m unittest -v test_study)
```

Results: 2024–26 combined 361/771 vs 375/771 with FG opportunity; range 374/771, kicker 374/771. Exact regular 25/67 vs 27/67 (full opportunity residual), ML 19/48 vs 20/48 (25% residual; MAE slightly worse). No production switch; maintain future prospective Lab-only evaluation. [Report](../../../lab/data/nfl-field-goal-context-2026-12-27.json).

Modern-kicker follow-up: annual 50% decay of prior league/team distance distribution and kicker residual evidence. Recent range 374/771; recent kicker 376/771. Exact saved DK regular 25→28/67, MAE 11.680→11.634; ML 19→20/48, MAE 11.456→11.449 at full residual overlay. Small sample, 2025 score error worsened, later-period evidence not independent of initial research; no promotion. Descriptive league kick trends use all matching scheduled completed game IDs; model subset further requires exact offensive and defensive team identity. All 67 archive rows also match scheduled kickoff/team identities and final scores. Optional `--predictions-output` exports prior-only per-game estimates to support separate research joins.
