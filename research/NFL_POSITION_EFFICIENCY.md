# NFL opponent position-group efficiency study

Research-only, manual replay. It does not update live projections, player-history,
official snapshots, grading files, or model selectors. No paid data is used.

## Reproduce

From the repository root, use an isolated scratch directory and Python with
pandas, pyarrow, NumPy and scikit-learn:

```sh
mkdir -p /tmp/fd-position-study
cp data/{pregame-snapshots,player-results,game-official-results}.json /tmp/fd-position-study/
python research/nfl_position_efficiency.py --work-dir /tmp/fd-position-study \
  --as-of 2026-12-27 --output /tmp/fd-position-study/nfl-position-efficiency-study.json
```

The runner downloads the public nflverse weekly player-parquet and schedule files
if missing; cached copies can be reused. The archived report includes SHA256
receipts for those exact local input bytes. Live archive files and weekly datasets
can refresh; a later rerun may produce different results if those bytes change.
The published Lab page includes aggregate scores, not individual archive records.

## Method

The target is observed regular-season player-market outcomes. Exact game/team/week
identity is checked against independent completed schedule rows. Each player and
opponent feature comes from strictly prior completed weeks; the program rejects
overlapping nominal weeks. Role eligibility is derived from prior workload, not
target-game touches. Since historical evaluation includes players with a weekly
stats row, it does not forecast inactive or missing-player opportunities.

The Regular-style control follows prior-weighted workload and regularized
efficiency, team allocation, the production positional yards-per-game rule
(QB passing, RB rushing and RB receiving), and the v4 workload/team-defense
interactions. It omits live-specific starter/role exceptions, game-script and
frozen calibration artifacts, so it is a reconstructed comparator rather than
an exact live replay. The ML-style control is the same Ridge feature set with
and without new signals, trained only on 2018–23; this is not the deployed ML.

Candidates include season/recent position-group efficiency, per-reception
efficiency, opponent-adjusted expected allowed production, position-group
workload, and a position-total baseline. All opponent rates shrink toward
league priors; weights are selected only in 2024 and 2025/26 are held out.
The pair confidence interval resamples games to account for player dependence.

The separate archived odds evaluation joins only records with exact game/player/
market, forecast and line plus verified provider, observation, save and kickoff
timestamps; official final identities and actual stats must agree. An unchanged
2024-selected multiplier is replayed on saved estimates, not fit on those odds
outcomes. Missing/ambiguous/nonmatching rows and pushes are not treated as wins
or losses. ML archived research candidates and exact count-card receipts are
distinguished from the current live selected ML card.

The weekly data does not identify the individual coverage assignment or reliable
current-season man/zone tendencies. Existing Lab coverage research is linked;
no invented coverage rates are used.

No position-efficiency adjustment is promoted from this study: all two-season
game-cluster intervals contain zero, and the saved-line improvements are small.
