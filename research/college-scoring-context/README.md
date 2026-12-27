# NCAA scoring-context experiment, Dec 27, 2026

**Recommend NCAAM ML totals only.** No changes to Regular, ML winner or spread, FBS, or historical locks. Same 55% Ridge / 45% boosted ML architecture. The candidate adds prior-game possession efficiency, opponent-adjusted points per possession, 2P/3P/FT rates, shot mix, offensive rebounding, and turnover tendencies (own and allowed). Four prior games per team, within season, and existing eight-hour final availability guard. Historical and current box sources are already used by production. Missing/invalid inputs fall back to baseline. Rollback via repository variable FOURTHDOWN_NCAAM_SCORING_CONTEXT=off.

| Holdout | Matched games | Original ML total MAE | New ML total MAE | Original team-score MAE | Totals-only team-score MAE |
|---|---:|---:|---:|---:|---:|
| 2024 | 4,883 | 13.418 | 13.253 | 8.166 | 8.102 |
| 2025 | 4,899 | 13.121 | 12.988 | 8.060 | 7.994 |
| 2026 | 4,843 | 13.816 | 13.653 | 8.352 | 8.286 |
| 2027 partial | 1,585 | 13.595 | 13.523 | 8.892 | 8.859 |

All games were season-forward holdouts. Current-season matched exact locked DraftKings totals (322) improve 173→183 hits on point projections and 173→185 on 10,000-draw majority O/U decisions; simulation Brier 0.2510→0.2463. All 322 had decisive model sides and non-push results. ATS in the exact paired subset is unchanged at 164/321; SU and margin error are unchanged. The all-features full-margin alternative lost 10 ATS calls (164→154/321) despite improving score/winner error, so **not promoted**. All 322 game simulations preserve every winner/ATS count and margin range from the baseline: draw the same original integer scoring margins, then adjust both sides equally using an independent fixed seed and stochastic rounding, bounded at zero. Pre-tip quote timestamps and archived finals must match exact game identity and scheduled tip; no new historical grade or frozen projection is created. Forecasts in the replay are reconstructed pre-tip-eligible fits (strict prior-season labels), not the exact original daily model fit. Official saved picks remain the source of truth for achieved future production hit rates.

FBS added regulation offensive drives/TD/FG/turnover/field position and opponent-adjusted points per drive. Source drives include scoring result, but not whether a drive ever crossed the red zone, so no exact red-zone or garbage-time claims. Mixed results: 2023/24 totals worse, 2025/26 modestly better, 2026 matched archived ATS 6→4/8 and total 8→8/8. No FBS promotion.

Reproduction (research only): fetch the same data as the existing basketball historical and current box/schedule sources in college_basketball/project.py. Use file names from lab/data/college-scoring-context-2026-12-27.json input hashes. FBS schedule, advanced and drive source paths follow research/training-history/fbs/fetch_fbs_history.sh (rename to schYYYY, advYYYY, drYYYY.gz or drYYYY), and separate archived quote source JSONs from research/ncaa/live. No source data is redistributed. Set FOURTHDOWN_COLLEGE_STUDY_INPUTS to a directory with data/ and cfbdata/ under it; install existing college requirements, run from repository root:

```
PYTHONPATH=. OPENBLAS_NUM_THREADS=2 python research/college-scoring-context/replay.py
PYTHONPATH=. OPENBLAS_NUM_THREADS=2 python research/college-scoring-context/replay.py --simulation
PYTHONPATH=. OPENBLAS_NUM_THREADS=2 python research/college-scoring-context/replay.py cfb
```

Historical archives can be corrected after publication. See the input hashes and result JSON for exact research inputs and evidence. The simulation calibration year is 2025, before the 2027 test.
