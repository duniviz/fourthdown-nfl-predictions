# NFL conditional joint score residual study — Dec. 27, 2026
**Research only. Keep the live score simulation unchanged.**

Follow-up to the [drive event](./nfl-drive-event-study-2026-12-27.md) and [overtime/mixture](./nfl-overtime-blend-study-2026-12-27.md) tests. The same 1,554 reconciled completed games and 33,521 drives support the same 756 heldout games. This is a follow-up on the same holdout seasons, not new independent evidence.

### Design

- Historical points centers use the same strict prior-week drive expectation as the drive/OT studies. Generate each game's pregame center without the game's outcomes. The residual library is then **frozen to completed prior seasons only**; no current evaluation-season residual enters a distribution fit.
- Compare exact current fixed-width seeded rounded normal with (1) empirical correlated joint residual resampling over all eligible prior residuals, (2) empirically sampled joint residuals stratified by prior predicted total <42 / 42–48 / 48+ and absolute margin <3 / 3–7 / 7+, and (3) Gaussian joint residuals using the stratified mean-centered historical covariance. Each sparse bin shrinks toward global residuals with 100 effective prior-game weights. All methods use the same fixed centers and 10,000 draws; no future-information or market-line feature.
- Empirical residuals are oriented favorite/underdog, recency weighted and centered to preserve the point forecast. The historical final-score residual already includes overtime, so no extra OT scoring was added.
- Choose by 2023-only average Brier, total-only Brier, and O/U hit rate; evaluate the 2024–26 games untouched. Compare separately against 54 verified saved Regular score centers and lines and 37 corresponding valid ML centers.
- Source: [nflverse PBP](https://github.com/nflverse/nflverse-data/releases/tag/pbp), CC BY 4.0. No actual individual-team total market quote is retained in the matched archive; only team points MAE is reported.

### 270-game tune (2023 only)
| Candidate | Total hits | Total Brier ↓ | Winner Brier ↓ | Spread Brier ↓ |
|---|---:|---:|---:|---:|
| Current fixed normal | 134/267 | 0.53075 | 0.45972 | 0.56333 |
| Global empirical residuals | 144/268 | 0.53296 | 0.46391 | 0.57472 |
| Binned empirical residuals | 139/268 | 0.53830 | 0.46394 | 0.57581 |
| Binned covariance normal | 134/268 | 0.53557 | 0.46349 | 0.56912 |
Both total and overall Brier select the existing fixed normal. O/U hit rate selects global empirical residuals; evaluate that candidate without changing anything.

### Untouched 756-game holdout
| Candidate | Winner hits | Spread hits | O/U hits | Team points MAE | Winner Brier ↓ | Spread Brier ↓ | Total Brier ↓ |
|---|---:|---:|---:|---:|---:|---:|---:|
| Current fixed normal | 479/753 | 349/745 | 370/753 | 7.529 | 0.45924 | 0.55179 | 0.51880 |
| Global empirical residuals | 476/753 | 351/744 | 376/753 | 7.533 | 0.46075 | 0.56708 | 0.53590 |
| Binned empirical residuals | 474/753 | 365/745 | 374/752 | 7.530 | 0.46373 | 0.57124 | 0.53481 |
| Binned covariance normal | 482/753 | 350/745 | 368/753 | 7.529 | 0.45960 | 0.55804 | 0.52393 |

Global empirical selected on tune-only O/U hit criterion picks 376/753 vs 370/753, but paired hit-rate difference CI -1.923 to +3.469 percentage points includes zero. Total Brier worsens .51880 → .53590 (paired week-block mean deterioration .01710; 95% CI +.01113 to +.02337); spread Brier worsens .55179 → .56708. Neither empirical binning nor conditional Gaussian covariance improves total Brier. Global residual intervals are narrower (80% predictive width 33.72 vs 38.96) but worse probability calibration.

### Per-season O/U-selected global empirical challenger
| Season | Current hits → candidate | Current total Brier → candidate |
|---|---|---|
| 2024 | 123→132/261 | 0.52932 → 0.54941 |
| 2025 | 144→136/269 | 0.50315 → 0.51562 |
| 2026 | 103→108/223 | 0.52522 → 0.54436 |

Probability performance worsens in every season. The 2025 hit count drops by eight.

### Exact archived pregame centers
Regular: current 19/54 totals vs empirical global 23/54, but total Brier .58970→.62673. ML: current 15/37 vs empirical global 16/37, but total Brier .55642→.59234. Individual team-point MAE essentially unchanged. Both archives are reconstruction tests centered on genuine saved pregame forecasts, not challenger predictions frozen before kickoff.

**Decision: not promoted.** The extra hits are not repeatable across seasons, and worse total and spread probabilities are substantial. The incumbent fixed normal also won both tune-only Brier criteria. No more distribution-weight searching on these same holdouts. No live prediction, model parameter, lock or grading record modified.

Reproduce: `python -m research.nfl_conditional_score_residual_study --cache /optional/local/pbp_cache`. Full [JSON results](./nfl-conditional-score-residual-study-2026-12-27.json).

