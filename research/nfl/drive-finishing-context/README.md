# NFL field position and red-zone finishing replay (December 27, 2026)

Research only. This is the completed experiment, not a new model, new schedule, or promotion decision.

## Question and method

Do actual possession starts, finishing rates, and neutral-script pace improve point predictions beyond an otherwise identical prior-week joint scoring model? This is separate from the earlier box-score pace/league-scoring context study: it builds drive aggregates from nflverse play-by-play.

- Only completed regular-season games from 2018–26, with full prior-week cutoff (all games from a week are withheld from the features and coefficient fitting for that same week).
- Historical team state uses up to 12 prior games, 5-game recency half-life, cross-season downweight of 0.55 and a 4-game pooled league prior. Several efficiency and scoring rates receive 50% opponent-quality adjustment using the opposing team's estimates frozen before that previous matchup.
- Baseline joint Ridge (alpha 100) uses historical points, play volume, EPA, yards/play, success, turnovers, season scoring context, rest, division flag and fixed dome indicator. No observed retractable roof state, current-game box score, postgame weather, or market line enters features.
- Finishing variant adds starting field position, drive TD/FG rates, red-zone entry and TD finishing, and explosive-play rates. Full-drive variant adds possession volume, plays/drive and prior neutral-game clock pace. Drive TD and FG are outcomes from completed prior drives; drive result and first known scrimmage/FG field position define starting position proxy; drives containing only kneels/spikes are excluded.
- Fit home/away points jointly from prior-week feature pairs. The tested total-only residual overlay takes a predeclared fraction of the *difference* in projected total between the otherwise identical context and baseline model. Add half the difference to each team score, preserving the point margin, winner and ATS direction before any score rounding. Never substitute an actual or market total for the forecast.
- 2023–24 diagnostic/tuning: choose from finishing and full-drive variants at 0, 25%, 50%, 75%, 100%; require no fewer O/U hits, no worse team-score MAE and lower total MAE, then choose lowest total MAE. 2025 and 2026 evaluated chronologically after selecting weight; 2026 coefficients may fit all completed previous weeks, but not outcomes from the evaluated week. Schedule totals are used only for grading and are not proven pregame DraftKings quotes. Fixed 50% alternatives are descriptive sensitivity checks, not extra selections.
- Frozen DraftKings archive is a separate retrospective overlay on official pregame forecasts, requiring exact game, teams, kickoff, forecast, line and official final identity; source DraftKings; valid quote timestamps and a pregame capture. ML requires selected model, source commit, matching game/market/source forecast and publication before capture. These challenger overlays were reconstructed from historical features, **not issued before those games**. No new saved picks were created.

## Results and decision

The tuning rule selected 25% finishing: 544 games, 539 decisive, 264 hits unchanged, total MAE 10.3874 → 10.3871. The change is negligible.

| Untouched evaluation | Baseline total MAE | Selected total MAE | Baseline O/U hits | Selected O/U hits | Team-score MAE |
|---|---:|---:|---:|---:|---|
| 2025 (272 games) | 10.5769 | 10.5972 | 125 | 124 | 7.4673 → 7.4664 |
| 2026 (230 games) | 11.2434 | 11.2256 | 93 | 97 | 7.5906 → 7.5863 |

Conservative exact DK lock sample:

| Model | Original total MAE | Overlay total MAE | Original hits | Overlay hits |
|---|---:|---:|---:|---:|
| Regular (61) | 12.2884 | 12.2955 | 23 | 23 |
| ML (44) | 11.9988 | 12.0177 | 17 | 18 |

The 2026 gain did not repeat in 2025; official-lock total MAE worsened and team-score differences are below 0.005 points. No meaningful repeatable gain and no change to production. Archived machine-readable result includes all tuning weights and fixed-half holdout variants, counts, bias, misses/pushes/no-picks and benchmark errors.

## Reproduce

Use Python 3 with pandas 2.2.3, pyarrow 25.0.1, numpy and scikit-learn 1.8.0. Free nflverse data is rolling and can be revised; use the input hashes below to compare to the original source snapshot. Historical lines are grading references only.

```bash
R=research/nfl/drive-finishing-context
W=$(mktemp -d)
SRC=https://github.com/nflverse/nflverse-data/releases/download
curl -fsSL "$SRC/schedules/games.parquet" -o "$W/schedule.parquet"
for y in $(seq 2018 2026); do
   curl -fsSL "$SRC/pbp/play_by_play_$y.parquet" -o "$W/pbp-$y.parquet"
done
OPENBLAS_NUM_THREADS=1 python "$R/study.py" --data-dir "$W" --repo . --output "$W/results.json"
```

Official inputs were read at main commit `b4a7acf68103589b32f675b8387cd891e0031ba9`. Input SHA-256:

```
d7941a4309f610a5ac48e7b3a336763c3f85964a7449f63cd516e927d8880bb6  data/game-official-pregame-locks.json
f6e6a3a97f751622f116ce4bb01876bb3ac4e48668042c163bf50c8562355d01  data/game-official-results.json
9832f8eea15c6cd7c8d06c511631a39ac82154eea5a28f3e506649f64e6dc54e  schedule.parquet
f7094b6b7e823a7fbd77702200a96596ca8ae838764eb43237df2b4f2f3006dc  pbp-2018.parquet
c336c366cdbc64eed18ada671a8dbe916051ea975f87ca2c454827633ed5353d  pbp-2019.parquet
05542194fdf3eed4b99d52847bba784bea3bea77448efa3b3acd6b640b5ab554  pbp-2020.parquet
4fa691f7e5db3c4ddb61b244f221e993779380166ed6cd20da7673a5bf3cc176  pbp-2021.parquet
0016adff5a7aa07463042cabea026fd2e002d2fa013f54ee7a4650b90181e59f  pbp-2022.parquet
9e829a9dc15d240de5254e4c1dc965507a980bc30db59ec80293505c09c0005f  pbp-2023.parquet
21965d501d33380e2f20a0b3330be18317c0111eb22e0b58e06f58c8dbc628d9  pbp-2024.parquet
2630195f81ef6ddbcc163fd9167eff2ea7a6a0a2bfc38fefbaaa59e7f5897321  pbp-2025.parquet
3c18b2c2adc3793d2b7179ffb3cad235c384287e61e81c835da67b74b2d93a26  pbp-2026.parquet
```

[Full captured results](../../../lab/data/nfl-drive-finishing-2026-12-27.json) · [Standalone report](../../../lab/nfl-drive-finishing-2026-12-27.html).
