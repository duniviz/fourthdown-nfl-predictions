# Men's College Basketball projections

This independent Division I basketball feed keeps the NFL and football models untouched. The historical training archive uses Kaggle's March Machine Learning Mania game results from the 1985 season forward, including regular-season and NCAA tournament scores. The active season's schedule, kickoff times, venue flags, and completed scores come from SportsDataverse's ESPN-derived schedule release.

The model is rebuilt from the full available history on each scheduled refresh. Its regular projection combines recent team scoring/defense, Elo strength, rest, and home court. The separate ML projection ensembles ridge regression and histogram gradient boosting on pregame features. Both predict margin and total, then derive expected points. DraftKings winner, spread, and total lines are shown only when ParlayAPI returns a current unambiguous quote; missing lines remain blank.

Sources:
- Kaggle competition archive mirror: https://github.com/Nate-Cheney/March-Machine-Learning-Mania-2026/tree/master/raw_data
- SportsDataverse/ESPN men's college basketball schedules: https://github.com/sportsdataverse/hoopR-mbb-data/blob/main/docs/datasets/schedules.md
- Live odds: ParlayAPI, sport key `basketball_ncaab`

The historical score file is score-only. Predictions do not include player availability, injuries, or lineup adjustments, and the published model output is a projection rather than a calibrated betting probability.
