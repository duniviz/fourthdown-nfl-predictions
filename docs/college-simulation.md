# College game simulation

Each DraftKings-listed game gets 10,000 score draws for each of Regular and
ML. The model's projected score and picks are unchanged. The display counts
wins, covers, overs, unders and pushes at the same line seen on that card.
If only a moneyline is available, it does not invent spread or total odds.
This runs after archival grading; it never changes a pregame lock.

For each model the sampler uses paired historical margin and total residuals
to preserve their dependence. Errors are oriented to the projected favorite
and pooled by projected margin, with a broader fallback when a band has fewer
than 80 observations. Each matchup/model has a stable random seed; scores
are nonnegative integers, with a simple extra-time approximation to avoid
tied college finals. The middle 80% shown is the 10th to 90th simulated
percentile, not a guarantee. Values in the panel are simulation frequencies,
not sportsbook probabilities or expected returns.

The initial tables sample up to 384 errors per band, based on forecasts fit
on seasons before the 2025 score data. The independent 2026 test used 774
FBS finals and 5,647 men's basketball finals. The 80% total ranges covered
80.6% (Regular) and 80.9% (ML) in FBS; 77.7% and 77.8% in basketball.
The high end of football win odds is overconfident: in the ML home-win bucket
of 80–100%, mean predicted 89.8% versus 85.1% observed. Cover and total
probabilities are not yet validated on prospective DraftKings locks.
The basketball Regular error table is for the underlying projection and was
not independently fit for the optional T-Rank blend.

To rebuild, run `python -m tools.build_college_simulation_errors FBS` and
`python -m tools.build_college_simulation_errors NCAAM`, setting `--cache`
and `--out` and using `--validation-season` when rolling the split forward.
Combine the outputs under `FBS` and `NCAAM` with top-level `"version":1`
in `college/simulation-errors.json`. Review validation before updating.
