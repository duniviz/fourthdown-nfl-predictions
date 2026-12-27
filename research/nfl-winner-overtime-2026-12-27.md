# NFL winner-only overtime estimate — December 27, 2026

## Motivation and methodology

Raw integer-score simulations do not resolve overtime: equal score draws are not realistic final NFL ties. The earlier joint overtime score experiment harmed spread hits, so its raw-score changes remain in the Lab. This study tests an independent **winner probability display**, not a new score distribution. Retain 14% of the tied-score mass as final ties and distribute the remaining mass proportionally to the existing decisive home and away counts. This preserves the relative decisive win ratio and does not change the winner lean, score draws, ATS or totals, props or official grading. No postseason correction is claimed.

- [nflverse schedule/results](https://github.com/nflverse/nfldata/blob/master/data/games.csv), regular season 2017 through December 26, 2026, with scores only for completed games. 10/2,613 were tied.
- Reconstructed chronological proxy: each team’s previous eight games (four pseudo-games at 22.5 points shrinkage), offense/other defense averages plus/minus one point home advantage, updated by completed week only. Same shared pace and Gaussian score-noise distribution; deterministic NumPy seed, 10,000 draws per game. **Not** historical deployed model predictions.
- Fit only the 2017–23 ratio of observed final ties (7/1,839) to mean tied-score mass (2.7743%). Rounded multiplier 0.14 chosen before evaluating 2024–26. This also accounts for the different absolute incidence of simulated equal scores from actual overtime starts: it is not a literal estimate of the chance an overtime game ends tied.
- Separate exact saved official pregame winner-count check; 21 matched final games for both models, no imputation of absent receipts. No selection or fit on those receipts. One actual tie in this very small group; it is not representative of the long-term final-tie rate.
- Higher scores are worse for the three-outcome Brier (home/away/tie), evaluated on all finals. Winner hit count excludes ties.

## Held-out chronological proxy

| Games | Actual tie rate | Raw tie estimate | Adjusted tie estimate | Raw Brier | Adjusted Brier |
|---:|---:|---:|---:|---:|---:|
| 774 | 0.388% | 2.770% | 0.388% | 0.462625 | 0.461313 |
| 2024 (272) | 0.000% | 2.768% | 0.388% | 0.463663 | 0.462159 |
| 2025 (272) | 0.368% | 2.775% | 0.389% | 0.459823 | 0.458432 |
| 2026 (230) | 0.870% | 2.765% | 0.387% | 0.464711 | 0.463719 |

Decisive winner calls unchanged (465 hits / 771 non-ties). Tie-only Brier 0.004434 → 0.003861. No hit-rate or profitability gain is claimed.

## Frozen exact-count check

| Model | Games | Raw tie | Adjusted tie | Raw Brier | Adjusted Brier | Winner hits |
|---|---:|---:|---:|---:|---:|---:|
| Regular | 21 | 2.648% | 0.371% | 0.459766 | 0.461674 | 15/20 unchanged |
| ML | 21 | 2.720% | 0.381% | 0.562625 | 0.566103 | 11/20 unchanged |

The small saved-count sample worsens Brier (one final tie, 4.76%) and does not prove improvement on production forecasts. User explicitly requested a more realistic tie percentage after the broad holdout test. Publish as a separately labeled, historical overtime-adjusted **estimate**, never a calibrated betting confidence or simulated count; preserve the original counts. New pregame receipts record the version. Old locks are unchanged; their equal score draws are labeled literally. Use the existing exact-count archive for prospective review, stratify by model and compare raw versus adjusted Brier on the same future finals.

Reproduce: `python research/nfl_winner_overtime_study.py /path/to/games.csv`.
