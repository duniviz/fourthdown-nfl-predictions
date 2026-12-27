# NFL totals: expected pace, weather and injury workload (December 27, 2026)

Research only. No live model, simulation, quotes, locks, archived projections, or grading changes.

## Method and evidence quality

Free nflverse schedules, weekly player stats, and injury reports for 2018–26; 2,280 prior-week feature rows. Each season/week is processed before the completed games from that week enter history. The baseline joint scoring Ridge (alpha 100) fits home/away scores on prior weeks only: points, offensive and opposing-defense play volume, EPA/play, yards/play, pass share, turnovers, recent league scoring, division and rest. Team history is shrinkage-weighted over at most 12 prior games. A separate prior-week Ridge estimates expected plays; contemporaneous box-score play volume is never an input to a target-game forecast.

A second Ridge (alpha 50) learns prior out-of-sample total residuals. Three independent feature sets:
1. Expected plays relative to 128 and its interaction with team/opponent EPA. This tests a nonlinear pace residual beyond existing linear play-volume context.
2. Wind over 10 mph, cold below 35°F and wind × prior pass dependence. Historical nflverse outdoor weather is **observed game-condition proxy, not a verified issued forecast**; fixed domes use neutral weather. Closed/retractable roof conditions and missing values are not inferred as weather observations.
3. Reported Out/Doubtful QB and skill-player workload among the player's previous six team games; use QB pass-attempt share or RB/WR/TE/FB target-plus-carry share, shrunk toward zero for light history, with Out weight 1 / Doubtful 0.75. 2018–24 historical injury files have per-row source modification timestamps; require valid timestamp within eight days and at least 30 minutes before kickoff, both teams represented, select latest nonconflicting status. These are timestamped **reported statuses**, not independently verified immutable snapshots or proof of actual absence. 2025–26 files omit timestamps entirely: their weekly reports are used only as an explicitly unverified retrospective proxy. Missing prior player identity/workload does not invent a replacement or use later box scores.

Pace/weather weights 0, 0.25, 0.5, 1 tuned on 2023–24 (require at least unchanged O/U hits and lower total MAE); injury same fixed weights tuned on 2022, then timestamped 2023/24 holdout and unverified 2025/26 proxy sensitivity. Models are refit on preceding weeks, not outcomes from the evaluated week. Historical schedule totals are grading references only, not model inputs or verified DraftKings quotes.

### Separate exact archived pregame replay

Strict official lock identity, DraftKings source, matching final teams, kickoff, forecast and line; verified quote before capture and kickoff, age ≤2h. ML requires matching selected candidate, GAME/market identity, source commit and pregame publication before lock. Weather must be a US NWS hourly forecast captured by lock, matching exact game/team/kickoff and hourly forecast period including kickoff. No historical observed weather substitutes for an issued forecast in this replay. Wind ranges use the maximum stated wind speed. For injury, use only matching pregame V2 history published before the frozen forecast, with both teams' explicit unmodeled-injury lists, named player's unambiguous prior workload, and exclude QB if already numerically adjusted. This is a transfer of learned residuals to frozen projections, **retrospective overlays, not prospective candidate forecasts**. 38 injury names had no match to prior history; no numeric workload for them. 110 timestamped projected/confirmed QB1 sides identified, 10 unambiguous prior leader changes, audited only; no postgame actual-starter substitution, and no proof of actual injury absence.

A separate exact rain/wind rule fits Ridge alpha 20 with no intercept on only lock weeks ≤13, then evaluates weeks 14–16. Feature inputs are issued rain chance above 25% and wind above 10 mph. Sample too small for reliable transfer.

## Results

| Historical test | Sample | Total MAE baseline → selected | O/U hits baseline → selected |
|---|---:|---:|---:|
| Pace 2025 | 272 | 10.6782 → 10.7339 | 130 → 129 |
| Pace 2026 | 236 | 11.1589 → 11.2095 | 109 → 107 |
| Weather proxy 2025 | 226 | 10.7471 → 10.7349 | 109 → 103 |
| Weather proxy 2026 | 89 | 11.1771 → 11.1948 | 39 → 39 |
| Timestamped injury status 2023 | 271 | 10.7097 → 10.7177 | 119 → 116 |
| Timestamped injury status 2024 | 271 | 9.9669 → 9.9864 | 132 → 139 |
| Untimestamped injury proxy 2025 | 272 | 10.6782 → 10.7362 | 130 → 126 |
| Untimestamped injury proxy 2026 | 236 | 11.1589 → 11.1056 | 109 → 107 |

| Exact DK saved-line replay | Sample | Total MAE baseline → selected | O/U hits baseline → selected |
|---|---:|---:|---:|
| Our pace | 61 | 12.2884 → 12.3803 | 23 → 21 |
| ML pace | 44 | 11.9988 → 12.2003 | 17 → 18 |
| Our issued weather | 41 | 11.5300 → 11.2926 | 16 → 17 |
| ML issued weather | 32 | 11.4503 → 11.3475 | 14 → 15 |
| Our unmodeled injury | 61 | 12.2884 → 12.2740 | 23 → 25 |
| ML unmodeled injury | 44 | 11.9988 → 12.0060 | 17 → 18 |

Exact separate rain/wind rule: Our Model train 17 games through Week 13, test 24 in Weeks 14–16, mean miss 11.6017 → 11.5511, hits 10 unchanged. ML had insufficient earlier samples. No current score or spread change recommended. Issued weather correction is most promising for prospective tracking; historical observed-weather proxy mixed, exact archive still small, and injury and pace results do not repeat. No profit claims.

## Reproduce

Use Python with pandas, pyarrow, numpy and scikit-learn. Source data is rolling; original input checksums below. The exact archive inputs came from main commit `9ca0b86eb6f32bb59a0e495f5af3edefb5d4abd9`.

```bash
W=$(mktemp -d)
SRC=https://github.com/nflverse/nflverse-data/releases/download
curl -fsSL "$SRC/schedules/games.parquet" -o "$W/schedule.parquet"
for y in $(seq 2018 2026); do
   curl -fsSL "$SRC/stats_player/stats_player_week_$y.parquet" -o "$W/player-$y.parquet"
   curl -fsSL "$SRC/injuries/injuries_$y.parquet" -o "$W/injury-$y.parquet"
done
OPENBLAS_NUM_THREADS=1 python research/nfl/contextual-total-residuals/study.py --data-dir "$W" --repo . --output "$W/result.json"
```

Input SHA-256:

```
dafe27293d4b4f8ffc54cacca4777be14826928e195b7086ff80bac34753a66f  data/game-official-pregame-locks.json
f6e6a3a97f751622f116ce4bb01876bb3ac4e48668042c163bf50c8562355d01  data/game-official-results.json
019a4e382b220f00aafa24191a596dac334735697253e7db75b222d644657a49  data/weather-history.json
f914621eb3a3bfe6f8999a69ce8c38f2b39352d33da5599ec6bab48d6c0fdb29  data/v2-history.json
c18795273c3b691dbe6a5007fe3e5404422ae4907719d468b0aba1b981624350  data/verified-starters.json
55efdce93cb1cd2bd01d12b032b2bf00b173f604dfc1f1924acc467fa767329c  schedule.parquet
be670231105e534df87651b8011b167a0a1c5dcf0c00d008ae771abc3f48dc11  player-2018.parquet
0fd27d9259da11a9469d278ad28b19ca30752986ccd955898f1cd72fd8d59e32  player-2019.parquet
8080b8f3ae9448efe9bdd2eb4d68cfedaf8603882d6823edce84ab5a8b52ef4c  player-2020.parquet
e271f6c83b2721412fd652616df17c71f3f2f0201339307f812e852c3dc57eb8  player-2021.parquet
b31f6543a42684aa7f83d45ca95a251b155fcf7866fbb1b3c82809cac32c7069  player-2022.parquet
634301a0b960bce2f4f3b182fdc798c81f2ec1d1e1143fc8f5febf7248808821  player-2023.parquet
72747f9277abd2cd3d4b3a172ba389d5eebcdc74727159ba7c16bd220767cf6a  player-2024.parquet
dc8496041f45d10b929686e09d294426a682071aca674492c4aa8985d8773be3  player-2025.parquet
eb352f862e51acfb210b8923fb0266ccdaa4475b182026ec67e9180fbfa2b153  player-2026.parquet
2ab4c15d0ce8e3afc57fb147d978076cfef848eec0a02f8da14c39b4a4a6db9b  injury-2018.parquet
b03af1ed05bd6327bb01ce9f12d91ce7eb01ddf605c5755f0643fcfe8702efb4  injury-2019.parquet
fc8d9c2af770a1af11182a8a3203e8ead780bfb1c08874694f2a7a07b2a1f454  injury-2020.parquet
14729f0b5debda57df4fce30465a1dd7a34509472669ea01900dbe611b5f9cd7  injury-2021.parquet
e25a1bd89d5a0c8ac384beef9a08b18de73e4b2e9457e43b4cad7c696ae469a7  injury-2022.parquet
5d8d881aabd613c3172231b33ac0b4397b3f383498f5e4509c31f3c77c3402a3  injury-2023.parquet
7ebabbba930a70bc7e4d257c7c41ca8708f147a4cdd4100956abcfbaf70f7fc1  injury-2024.parquet
c7637c2f6347194426a8582a984aac82a6bf8ab06af72cdd96666a2e0733ab24  injury-2025.parquet
d31b6219429ed2f3ddb8210ff11f3ef6ac6f9791deb396d522c069f8b6dd3951  injury-2026.parquet
```

[Exact original numeric report](../../../lab/data/nfl-contextual-totals-2026-12-27.json) · [Lab summary](../../../lab/nfl-contextual-totals-2026-12-27.html). CLI path arguments were added for reproducibility; archived results not regenerated.
