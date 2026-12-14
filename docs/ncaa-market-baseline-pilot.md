# NCAA market baseline pilot

Research only: no production forecast, job, or source changes. The comparison separates the independent model, the market, and a fixed 50/50 blend. No choice of blend weight was optimized on these samples.

## Men's basketball

Use completed, non-neutral games February 1–21 from the SportsDataverse ESPN schedule, joined to the historical results by exact date, normalized home/away names and final score. Reconstruct the current T-Rank-weighted Regular score using only the previous calendar day's T-Rank snapshot, and only earlier completed results in the in-house inputs. Select 40 eligible games per season before retrieving any odds, by stable game-ID hash. Match the provider and team IDs in [ESPN's event odds schema](https://py.sportsdataverse.org/docs/mbb/reference/core/game). Use the sportsbook's explicit open and close fields; never use current or in-play odds. The pilot uses ESPN BET for 2025 and DraftKings for 2026 (ending-season years). Where team-side or provider identification fails, exclude the row.

Compare three winner picks on the same decided results: the reconstructed Regular, the opening moneyline favorite, and 50% Regular projected margin plus 50% opening spread-implied margin. For spread and total picks, use the independent and blended projected values against the expressly labeled close, with pushes and no-picks separate. A market has no independently meaningful ATS/O/U pick against its own line. The endpoint does not provide the exact times of each open/close quote, so this is retrospective, not validation of FourthDown's normal pregame lock. It also does not establish performance on neutral courts or seasons outside the sample.

Run `python -m tools.ncaam_market_pilot --cache DIR --output report.json`. DIR must contain `2025.csv` / `2026.csv` (SportsDataverse ESPN schedules), `2025.zip` / `2026.zip` ([T-Rank date bundles](https://barttorvik.com/trank-time-machine.php)), and the existing historical basketball CSV inputs under `input/` as used by the earlier external-ratings study. No raw source data is committed.

## Football

The [Prediction Tracker NCAA archive](https://www.thepredictiontracker.com/ncaaarchive.html) is a market **proxy**, not a DraftKings record. Its opening spread and separately updated spread lack bookmaker identity and quote timestamp in the historical files. Use the archive-provided home-oriented convention and validate the matched schedule and final score. The results field named total is the final score sum, **not** the posted over/under, so do not grade totals from it.

## Men's basketball results

| Ending year and provider | Winner (Regular / favorite / hybrid) | Spread vs close (Regular / hybrid) | Total vs close (Regular / hybrid) |
|---|---:|---:|---:|
| 2025 ESPN BET | 27 / 27 / 27 of 38 | 19 / 19 of 40 | 24 / 26 of 40 |
| 2026 DraftKings | 29 / 28 / 27 of 38 | 17 / 19 of 40 | 16 / 17 of 40 |

Small samples; do not promote. The blend did not improve winner picks, while on the DraftKings subset it improved two ATS outcomes and one total outcome. These are archived opener-vs-close results, not a preserved time-of-our-lock replay.

[Basketball pilot data](../research/ncaa/2026-12-07-mbb-market-pilot.json)

## Football proxy results

The archive's positive spread convention means the home team is favored; convert to projected home margin and flip when the source orientation is reversed. The current pace ML is re-fit on prior seasons and tested on 1,560 games from 2023–2025 with unique season, matchup and final-score joins and qualifying pace features. These are fixed-cohort correct-winner counts. A model with no winner pick does not receive credit; no-pick counts are shown separately.

| Variant | Winners (of 1,560) | Winner no-picks | Margin MAE | ATS vs updated quote (W–L–push / no-pick) |
|---|---:|---:|---:|---:|
| Regular | 1,088 | 0 | 13.3445 | 758–757–45 / 0 |
| Pace ML | 1,088 | 1 | 12.7081 | 760–753–45 / 2 |
| Opening market favorite | 1,122 | 18 | 12.1737 | 636–633–39 / 252 |
| 50/50 pace + opener | 1,131 | 0 | 12.2953 | 750–762–45 / 3 |
| Updated market favorite | 1,124 | 3 | 12.0538 | Not a pick against itself |

Opening favorite is inferred from the recorded spread, not the moneyline. The hybrid picked 43 more winners than pace ML and nine more than the opening favorite, but had worse margin error than the opener and lower ATS hit rate than independent pace ML (49.6% vs 50.2% among decided picks). Keep in shadow research. Neither the closing bookmaker nor the exact time of the archived updated line is established. No football totals were graded. The current published football data had no completed locks for a real DraftKings cohort at this check.

Run `python -m tools.fbs_market_proxy_study` from the repository root.
