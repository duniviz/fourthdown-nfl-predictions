# College boosted-tree challengers (December 7, 2026)

**Research only.** Do not replace the live 55% ridge / 45% histogram-boosted tree blend based on this benchmark.

Each challenger used the existing pregame feature definitions and recency weights with fixed hyperparameters. Margin and total were modeled separately. Each fold fits only seasons before the evaluation season. In-season team features may use the earlier completed games in that season, with the existing eight-hour score guard. The test uses available source history as of December 7, 2026 04:20 UTC, not archived copies of individual live forecasts. Models use season-start training folds; live models can also learn from completed current-season games. Football uses the same pace eligibility/fallback logic for all three models. The partial newest seasons are separate in the tables.

## Winner accuracy

Counts are on games where all three picked a side. No picks and score ties are excluded; they don't count as misses.

| Sport / holdout | Paired games | Current ML | CatBoost | XGBoost |
|---|---:|---:|---:|---:|
| FBS 2023 | 791 | 572 | 565 | 576 |
| FBS 2024 | 798 | 552 | 550 | 548 |
| FBS 2025 | 807 | 571 | 575 | 582 |
| FBS 2026 (partial) | 774 | 554 | 553 | 546 |
| **FBS total** | **3,170** | **2,249 (70.9%)** | **2,243 (70.8%)** | **2,252 (71.0%)** |
| Men’s basketball 2023 | 5,595 | 4,013 | 4,002 | 4,001 |
| Men’s basketball 2024 | 5,601 | 4,018 | 4,026 | 4,015 |
| Men’s basketball 2025 | 5,647 | 4,093 | 4,083 | 4,079 |
| Men’s basketball 2026 | 5,584 | 4,021 | 4,017 | 4,014 |
| Men’s basketball 2027 (partial) | 1,931 | 1,489 | 1,489 | 1,482 |
| **Men’s basketball total** | **24,358** | **17,634 (72.4%)** | **17,617 (72.3%)** | **17,591 (72.2%)** |

## Average error in points (all eligible games)

| Sport / metric | Current ML | CatBoost | XGBoost |
|---|---:|---:|---:|
| FBS margin | 12.809 | 12.803 | 12.839 |
| FBS total | 12.829 | 12.834 | 12.807 |
| Men’s basketball margin | 9.681 | 9.694 | 9.684 |
| Men’s basketball total | 13.544 | 13.562 | 13.564 |

## Archived lines (same-game tests only)

Football: [Prediction Tracker](https://www.thepredictiontracker.com/) opening and updated reference spreads, 2023–25. The records are **not verified DraftKings**. Positively signed home margin from the archive is converted to a signed home spread. Matching requires unique team labels and final-score orientation. Football totals are not tested because the archive does not label a sportsbook total.

Basketball: 80 non-neutral archived ESPN events from February 1–21, 2026 chosen by a stable hash after uniquely joining the final date, teams, and scores. Only exact DraftKings provider and home/away ID matches are accepted. The ESPN open and close fields lack exact historical quote timestamps, so these are a separate sample from the live DraftKings cutoff test.

| Sport / market | Paired games | Current ML | CatBoost | XGBoost | DK favorite |
|---|---:|---:|---:|---:|---:|
| FBS spread | 1,890 | 945 | 939 | 944 | — |
| Men’s basketball winner | 79 | 52 | 52 | 52 | 55 |
| Men’s basketball spread | 79 | 40 | 41 | 40 | — |
| Men’s basketball total | 77 | 31 | 35 | 34 | — |

The JSON also records the separately paired cohort for a fixed 50/50 blend with the archived opener. The opener is never reused as the grading line for spread or total.

## Reproduce

With scikit-learn plus `catboost==1.2.8` and `xgboost-cpu==3.1.3` installed, run:

```sh
python -m tools.ncaa_boosted_challengers football --cache /tmp/college-backtest --output /tmp/football.json
python -m tools.ncaa_boosted_challengers basketball --cache /tmp/college-backtest --output /tmp/basketball.json
```

No production workflow, picks or odds capture is modified.
