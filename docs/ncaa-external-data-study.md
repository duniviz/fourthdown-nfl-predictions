# External pregame ratings: NCAA accuracy research

Public rating sources were screened for **point-in-time** availability before testing. None of these changes live picks.

| Source | What we verified | Decision |
|---|---|---|
| [Bart Torvik T-Rank Time Machine](https://barttorvik.com/trank-time-machine.php) | Downloaded season bundles ending in 2022–2026; used dated offense, defense, tempo and strength values from the previous calendar day. | Run basketball replay. |
| ESPN BPI | The public 2025 season endpoint returned the same July 16, 2025 rating run with and without January 15 and February 15 date queries. | No verified dated history on that route; don't use those end-of-season ratings for past games. |
| [KenPom Archive and FanMatch](https://kenpom.com/api-documentation.php) | Dated historical snapshots and projections exist. The [annual API subscription](https://kenpom.com/register-api.php) is paid and the [API terms](https://kenpom.com/terms-api.php) restrict public display and web-app uses. | No purchase or live integration. A private benchmark would require authorized access and attribution. |
| [CollegeBasketballData](https://api.collegebasketballdata.com/data-availability) | Historical ratings API requires authentication; the service lists Tier 3 for earlier seasons. | No regression result without authorized access. |

Run `python -m tools.ncaam_external_ratings` after installing the basketball requirements, or manually run the **NCAA external data accuracy study** workflow. The JSON includes coverage and archive hashes. The replay compares the opponent-adjusted Regular and ML from the earlier study against T-Rank variants on the same games, with strictly prior-season fits and no season-end rating fields. The 2026 basketball history does not include the 2026 NCAA tournament. We do not bundle third-party raw ratings.

Winner hit rate is the primary measure. Total and margin error are secondary; spread and total hit rates remain unavailable until a matching pregame DraftKings archive is attached.

## First results: basketball

[Machine-readable T-Rank replay](../research/ncaam-trank-study-2026-12-07.json):

| Paired winner picks | Baseline hits | T-Rank challenger hits |
|---|---:|---:|
| Regular, 7,008 compared games | 5,090 | 5,133 |
| ML, 7,016 compared games | 5,090 | 5,088 |

The Regular blend improved both test windows (+31, +12). Adding T-Rank to ML was mixed (−8, +6). Approximately 62% of the two result archives matched both ratings; don't generalize this to unmatched games. The challenger is worth further testing for Regular, not an automatic upgrade for ML.

## First results: football possessions

A separate read-only pace replay used [SportsDataverse ESPN game-level drives](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_cfb_drives) for 2014–2025. It loaded 10,296 drive games and 17,472 schedule games. It kept only completed FBS matchups and regulation offensive drives with 1–30 offensive plays; deduplicated game, team and drive IDs; retained games where each side had 7–25 eligible drives and 35–130 offensive snaps. For each target kickoff, it admitted only earlier games with an eight-hour buffer, kept up to eight same-season prior games, and required at least two per team for the matched test. Pace variables were each side's and its previous opponents' weighted drives and offensive snaps, sample sizes and cross-team means (0.9 game decay, shrunk with three prior games at 12 drives and 67 snaps). The unaugmented and pace ML variants used the existing FBS model families, earlier-season training and identical test games. Missing pace training observations used an availability indicator, not fabricated drives.

| Season | Matched | Current ML winner hits | Pace ML winner hits | Current total MAE | Pace total MAE |
|---|---:|---:|---:|---:|---:|
| 2023 | 635 | 449 | 449 | 12.9188 | 12.9036 |
| 2024 | 639 | 439 | 439 | 13.0478 | 12.9545 |
| 2025 | 652 | 463 | 468 | 12.6303 | 12.5339 |
| All | 1,926 | 1,351 | 1,356 | | |

All five additional winner hits came in one season. Totals error fell only a fraction of a point. With no paired time-stamped market lines this is not evidence of improved over/under or ATS hit rate. Retain pace as a challenger, not a live change.
