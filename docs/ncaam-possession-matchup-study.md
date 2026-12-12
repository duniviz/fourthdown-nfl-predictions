# Men's college basketball: rebound and foul matchups

The production ML already uses each team's offensive rebounding and free-throw attempt rates. The challenger adds opponent rates allowed and combines the two sides to estimate each matchup's rebounding and free-throw profile. It uses four to twelve prior games for each team, same-season only, and keeps the production model architecture and incumbent features fixed. It uses the same eight-hour final-score guard as the existing feature generator; pregame predictions do not ingest the target game's stats.

Each training set stops before its evaluation season. The 2024–26 tests use historical game and detailed box archives; the 2027 partial-season holdout uses the public ESPN/SportsDataverse schedule and team boxes through December 12. The prior-seasons-only training policy is common to both sides, so the replay tests the production ML recipe, not the exact historical daily fit or live cards. Season years refer to the year in which that season ends.

| Holdout | Winner decisions | Baseline wins | Challenger wins | Baseline total MAE | Challenger total MAE |
|---|---:|---:|---:|---:|---:|
| 2024 | 4,828 | 3,436 | 3,439 | 13.418 | 13.356 |
| 2025 | 4,853 | 3,462 | 3,462 | 13.121 | 13.088 |
| 2026 | 4,795 | 3,374 | 3,376 | 13.816 | 13.780 |
| 2027 partial | 1,059 | 742 | 740 | 13.571 | 13.557 |
| Combined | 15,535 | 11,014 | 11,017 | 13.459 | 13.417 |

Winner comparisons exclude rows where either model's rounded margin has no direction. Error comparisons include all eligible paired projections. The historical archive lacks verifiable pretip DraftKings snapshots. In the partial-season archive, only nine contemporaneous spreads and totals (and eight winner markets) matched eligible completed games. The data do not establish improved spread or total hit rates. Shot locations and confirmed absences were not included.

**Decision:** Keep the live models. The gain is only three more winners and about four-hundredths of a point in total error, with two fewer correct winners in the current-season check.

Reproduce:
```
python -m tools.ncaam_possession_matchup_study
python -m tools.ncaam_possession_matchup_study --years 2027 --output /tmp/mbb-possession-current.json
python -m unittest discover -s tests -p test_ncaam_possession_matchup_study.py
```
