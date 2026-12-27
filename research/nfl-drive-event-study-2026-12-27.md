# NFL drive-event distribution study — December 27, 2026

**Research only. Do not promote or overwrite any pregame forecast, locked line, receipt, or result.**

### Method and data

- [nflverse public play-by-play release files](https://github.com/nflverse/nflverse-data/releases/tag/pbp), 2021–2026 (through completed Week 15), licensed [CC BY 4.0](https://github.com/nflverse/nflverse-data/blob/main/LICENSE.md). Derived data only; no raw files republished. The [PBP data dictionary](https://nflreadr.nflverse.com/articles/dictionary_pbp.html) documents the fixed-drive fields.
- 1,554 of 1,583 completed regular-season games reconciled to the final score; 33,521 regulation possessions accepted. 29 games were excluded because of incomplete/mismatched final score or drive scoring that could not be assigned reliably. Transient scoreboard reversals were accepted only when corrected within one possession, with nonnegative drive-net points and exact final reconciliation.
- Every test week in 2024–2026 used strictly earlier completed weeks. The 756-game heldout set never contributed current-week outcomes, score, or play-by-play to that week's fit. Fixed shrinkage, location factor, and recency weights; no tuning on heldout outcomes.
- Per-possession categorical outcomes include TD, FG, punt, turnover, turnover on downs, missed FG, end half, defensive/return TD and safety. Actual net scoring increments capture PAT and two-point outcomes, including scoring against the possession. Team offense and opponent-defense category frequencies are smoothed toward league rates. Empirical paired possession counts capture correlated game pace without assuming two independent team drive totals.
- Each method draws 10,000 score pairs per game. The event model samples multinomial drive endings, then empirically samples prior OT increments after regulation ties. The normal comparison replicates the existing rounded, nonnegative scoring distribution (shared pace SD=3, independent team SD=10); it is recentered on the same expected regulation score as the event model to isolate distribution effects. Normal+OT uses the identical normal samples and the same historical OT procedure as the event variant.
- The archived comparison uses the same saved Regular home/away point centers and verified archived DraftKings spread/total, matched to official final scores. Those challenger simulations are retrospective research, **not** pregame saved forecasts. Exact original receipts, when available and timestamp-matched, are separately compared. Historical broad test spread/total lines are nflverse schedule values, not the site's locked DK snapshots.
- Individual team points MAE is average absolute error across each home and away team point forecast (not a game-total error). No genuine team-total market quotes were present in the matched official lock set, so no team-total bet-hit percentage is claimed.
- Fields not modeled: field-position evolution, ordered possession time/clock, play calls, injuries, coverage, player-specific efficiency, in-game score-driven decisions, and explicit overtime possession sequence. The OT increments use prior observed rule eras with a pooled fallback when a regime has fewer than 20 OT games; this is not a full rules simulator.

### 756 chronological holdouts

| Metric | Event | Rounded normal (same center) | Rounded normal + same empirical OT |
|---|---:|---:|---:|
| Winner hits | 481/753 (63.9%) | 476/753 (63.2%) | 477/753 (63.3%) |
| Spread hits | 349/745 (46.8%) | 348/745 (46.7%) | 346/744 (46.5%) |
| Total hits | 375/752 (49.9%) | 369/752 (49.1%) | 373/753 (49.5%) |
| Individual team points MAE | 7.530 | 7.528 | 7.525 |
| Margin MAE | 10.359 | 10.362 | 10.362 |
| Total MAE | 10.495 | 10.477 | 10.474 |
| Total CRPS | 7.520 | 7.526 | 7.524 |
| Winner Brier (3 outcomes) | .45765 | .45906 | .45828 |
| Spread Brier (3 outcomes) | .54938 | .55131 | .55013 |
| Total Brier (3 outcomes) | .52309 | .51924 | .51889 |
| Simulated final tie | 0.193% | 2.681% | 0.154% |

Actual ties 0.397%. The event model is slightly closer on spread-push probability (1.199% vs observed 1.455%; normal 0.918%). Spread/total Brier includes pushes; hit counts exclude pushes and refuse exact 50/50 side ties. Denominators differ only where the simulated side is exactly tied. Full per-season numbers, interval coverage, and positive-side 10-bin calibration error are in [the raw aggregate result](./nfl-drive-event-study-2026-12-27.json).

### 54 verified archived pregame games (same saved Regular score center)

| Metric | Event | Rounded normal | Rounded normal + same empirical OT |
|---|---:|---:|---:|
| Winners | 35/53 | 35/53 | 35/53 |
| Spread | 26/54 | 27/54 | 26/54 |
| Total | 23/54 | 20/54 | 21/54 |
| Team points MAE | 8.106 | 8.103 | 8.097 |
| Total Brier | .59607 | .59057 | .58904 |

Only 15 winner receipts and one total receipt qualified for direct, exact saved comparison. The reconstructed event model did not beat their Brier scores. Insufficient spread receipts for an exact comparison. This is not equivalent to live frozen-count testing.

### Decision

Keep research-only. A few additional O/U or winner hits do not outweigh worse total probability calibration and essentially unchanged score errors. The most credible improvement is reducing unrealistically frequent final ties; the simple OT correction also does that, so the effect is not proof that replacing the distribution is beneficial. Evaluate overtime separately before any change. Do not infer profitability from retrospective hits.

Run: `python research/nfl_drive_event_study.py --cache /optional/local/pbp_cache` (Python 3, numpy, pandas, pyarrow, scipy; downloads free parquet files if not cached; outputs JSON without publishing any data). The archived snapshots in the report used completed data available on 2026-12-27; upstream records can be revised.
