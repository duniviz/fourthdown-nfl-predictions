# Prior-only QB completion workload challenger (January 1, 2027)

Research only; no production forecast, raw algorithm, recommendation, odds
refresh, or historical lock changes.

## Evidence used to choose the challenger

Historical PFR snap files (2020–2026), NFLverse regular-season PBP, and unique
PFR→GSIS player mapping. Training used preceding seasons only. For the 2024/25
holdouts, the form-only and workload/snap models both used StandardScaler and
Ridge(alpha=50); the incremental residual was capped at ±2 completions and the
blend was selected by pooled holdout MAE (0,.25,.5,1 grid; alpha=1 chosen).
The prior-only completion model improved MAE from 5.630 to 5.6001 (1,089
historical player-game forecasts). In the broader snap replay, the
completion MAE improved every holdout year. The retrospective 2026 exact
saved-line screen used unique snapshots, timestamped quote not more than
2h old, identical published line and Regular projection, and same verified
actual. The selected ML detail from the existing official-lock grader matched
the snapshot's game, player name, Regular projection, line and actual.

| market | incumbent | challenger | same rows | incumbent MAE | challenger MAE |
|---|---:|---:|---:|---:|---:|
| ML completions | 50 hits | 54 hits | 109 | 5.527 | 5.416 |
| Regular completions | 98 hits, 2 no-picks | 96 hits | 179 | 5.159 | 5.121 |
| ML receptions | 135 hits, 1 no-pick | 136 hits | 257 | 1.640 | 1.634 |
| ML receiving yards | 416 hits, 4 no-picks | 410 hits | 779 | 20.673 | 20.660 |

ML completion hits by week: 12 (3→3, 9), 13 (11→11, 23), 14 (13→13, 28),
15 (12→14, 28), 16 (11→13, 21). No outcome pushes in the 109 rows. Regular
attempts had a small improvement driven by no-pick conversions, and receiving
outcomes were mixed; do not promote them. Retrospective inputs were conditioned
on actual participation; this is **not** a prospective frozen challenger.
Exact selected incumbent evidence used the existing published grader and
strict matching, not independent verification of every legacy batch commit.
Archive snapshot: main repository commit
`6ca37f4befc529ef1d49c79963cf1a3562669d6a`; historical PBP through available
Week 16 rows.

## Prospective protocol

- Train fixed prior-season models. All player histories include only prior
  completed REG games on the same team; require 3 history games and 5 recent
  pass attempts, reconstruct features on a synthetic next-game row. Only
  prior counts, completion rates, yards, snaps, snap share, and team/opponent
  pass volumes are used. Require complete prior schedule/PBP/snap team
  coverage; incomplete source fails closed.
- Prepare weekly artifact outside kickoff capture; SHA-256 source hashes,
  coefficients, exact feature order, history cutoff and input identities
  archived under `lab/data/nfl-completion-snap-inputs.json`.
- Apply only to an already published selected ML completions candidate.
  Candidate = max(0, incumbent + clip(extended - form,-2,+2)); no fitting on
  the held-out quote, line, or game outcome. No override to Regular/ML.
- Verify exact game/team/opponent/GSIS, official confirmed starter and active
  status; no inference from missing injuries. Count producer row full hash
  and exact published original batch commit, provider timestamp and matching
  DraftKings quote must precede kickoff. New receipt only inside real
  T−40..T−5 window; missing or stale inputs remain absent. Immutable identity
  per game, player, market; a publish guard drops new uncommitted entries
  outside their pregame window.
- Grade only exact verified final result with same line and Regular source
  projection. Preserve all previously frozen records; no picks and pushes
  separate, paired decisions only for fair hit rate.

Sources: https://nflreadr.nflverse.com/reference/load_snap_counts.html ,
https://nflreadr.nflverse.com/reference/load_pbp.html .
No paid APIs or extra lines. Data source attribution to PFR and nflverse.
