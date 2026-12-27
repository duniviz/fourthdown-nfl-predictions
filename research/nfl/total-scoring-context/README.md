# NFL total scoring context (Dec 27, 2026)

Research only. No live scoring, simulations, odds, locks, or promotion behavior changed.

## Results

67 finalized official Regular totals (25 hits, 42 misses), 48 with valid selected ML lineage (19 hits, 29 misses). Regular was high by 4.63 on DK totals <=42 and low by 5.82 on totals >47. Pregame rain probability >=50%: 12 Regular forecasts averaged 9.28 too high; wind >=15 mph: 10 averaged 5.98 too high. This is an audit, not causal weather proof, and the weather sample is small. Actual roof position is audited, not used as a forecast input; only the fixed-dome label is used in historical fitting.

All candidate feature rows are built from completed prior weeks, including prior-season downweights. Model coefficients are refit before each week; current-week totals, player stats, and market prices never enter predictions. Player box totals proxy play pace (not literal drive counts). EPA proxy baseline is not the exact deployed model. The joint Ridge fits home/away scores within a single pooled scoring model and sums them; other variants estimate total directly, correct baseline residuals, or adjust for recent league scoring. Ridge alpha 100 and 25/50% overlay factors are fixed, not optimized on held-out games. Archived nflverse schedule lines are grading references only, not proven pregame DK quotes. Earlier 2023/24 diagnostic and 2025/26 held-out seasons are separated.

50% joint-score residual overlay (half the difference between joint Ridge and EPA proxy) over exact frozen forecasts: Regular 25/67 -> 29/67 with MAE 11.680 -> 11.513; ML 19/48 -> 20/48 with MAE 11.456 -> 11.347. Weeks 14–16 alone, Regular 14/34 -> 18/34; ML 12/34 -> 13/34. However the standalone joint candidate lost historical over/under hits in both 2025 and 2026; 2025/26 combined baseline hits 248/502 versus joint 224/502. These are retrospective overlays, not frozen candidate forecasts. No production change recommended. Half-shrinking to the exact official pregame line lowers score error but mathematically cannot change directional picks, so is not a hit-rate improvement. Further testing should prospectively freeze the residual overlay and evaluate over/under hit rate on matched quotes, with no-pick and push separated.

## Reproduce

Use Python with pandas, pyarrow, numpy, scikit-learn. Free nflverse data is rolling and may be revised; reproduce on the same source snapshot when possible.

```sh
D=research/nfl/total-scoring-context
W=$(mktemp -d)
SRC=https://github.com/nflverse/nflverse-data/releases/download
curl -fsSL "$SRC/schedules/games.parquet" -o "$W/schedule.parquet"
for y in $(seq 2018 2026); do
  curl -fsSL "$SRC/stats_player/stats_player_week_$y.parquet" -o "$W/player-$y.parquet"
done
python "$D/study.py" --schedules "$W/schedule.parquet" --player-dir "$W" \
  --locks data/game-official-pregame-locks.json --finals data/game-official-results.json \
  --weather data/weather-history.json --output "$W/results.json"
(cd "$D" && python -m unittest -v test_study)
```

Snapshot report: [JSON](../../../lab/data/nfl-total-scoring-context-2026-12-27.json).

Input hashes (SHA-256): schedule ce6c8c5aa235f181110b4759a227e6ab25f92e18a8584ba3d7879cb9b84434e0; official locks d7941a4309f610a5ac48e7b3a336763c3f85964a7449f63cd516e927d8880bb6; official results f6e6a3a97f751622f116ce4bb01876bb3ac4e48668042c163bf50c8562355d01; weather 019a4e382b220f00aafa24191a596dac334735697253e7db75b222d644657a49.

Player data:
```
2018 be670231105e534df87651b8011b167a0a1c5dcf0c00d008ae771abc3f48dc11
2019 0fd27d9259da11a9469d278ad28b19ca30752986ccd955898f1cd72fd8d59e32
2020 8080b8f3ae9448efe9bdd2eb4d68cfedaf8603882d6823edce84ab5a8b52ef4c
2021 e271f6c83b2721412fd652616df17c71f3f2f0201339307f812e852c3dc57eb8
2022 b31f6543a42684aa7f83d45ca95a251b155fcf7866fbb1b3c82809cac32c7069
2023 634301a0b960bce2f4f3b182fdc798c81f2ec1d1e1143fc8f5febf7248808821
2024 72747f9277abd2cd3d4b3a172ba389d5eebcdc74727159ba7c16bd220767cf6a
2025 dc8496041f45d10b929686e09d294426a682071aca674492c4aa8985d8773be3
2026 7b6e1f9166cae8e78f55513520cb5b3279975ed61cf2f6911f9bca6225a0e485
```
