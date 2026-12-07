# Men's College Basketball projections

This independent Division I basketball feed keeps the NFL and football models untouched. The historical training archive uses Kaggle's March Machine Learning Mania game results from the 1985 season forward, including regular-season and NCAA tournament scores. The active season's schedule, kickoff times, venue flags, and completed scores come from SportsDataverse's ESPN-derived schedule release.

The model is rebuilt from the full available history on each scheduled refresh. Its regular projection combines recent team scoring/defense, Elo strength, rest, home court, and rolling four-factor/efficiency stats. The separate ML projection ensembles ridge regression and histogram gradient boosting on those pregame features. Advanced features are derived from public detailed historical box scores from 2003 onward and current SportsDataverse team boxes; the score-only training archive still reaches back to 1985. The rolling feature builder uses only games completed before each matchup. Both predict margin and total, then derive expected points. DraftKings winner, spread, and total lines are shown only when ParlayAPI returns a current unambiguous quote; missing lines remain blank.

Sources:
- Kaggle competition archive mirror: https://github.com/Nate-Cheney/March-Machine-Learning-Mania-2026/tree/master/raw_data
- Kaggle detailed regular-season and tournament box scores for four-factor inputs: https://github.com/Nate-Cheney/March-Machine-Learning-Mania-2026/tree/master/raw_data
- SportsDataverse/ESPN men's college basketball team box scores: https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_mens_college_basketball_team_boxscores
- SportsDataverse/ESPN men's college basketball schedules: https://github.com/sportsdataverse/hoopR-mbb-data/blob/main/docs/datasets/schedules.md
- Live odds: ParlayAPI, sport key `basketball_ncaab`

The historical score file is score-only. Predictions do not include player availability, injuries, or lineup adjustments, and the published model output is a projection rather than a calibrated betting probability.

## Regular T-Rank input

Regular uses the tested **35% dated T-Rank blend with our opponent-adjusted Regular** when both teams match a dated snapshot from the last two Central calendar days before publication. Nothing from the current calendar day or later is used. Games without a clean match, and all games during an archive outage, keep the existing Regular projection. ML retains its existing model and inputs. The feed records the per-game Regular source and the number of matchups with the blend; it publishes no raw T-Rank ratings. See [the paired replay](../docs/ncaa-external-data-study.md).

### Tournament season

Regular games keep their existing 10-day window and DraftKings matching.
Starting in late February, men's conference tournaments, March Madness, and
other named postseason games have a 45-day window. The regular ESPN schedule
CSV includes conference tournaments (even when tagged as regular season by
ESPN). A separate ESPN tournament scoreboard fills in the NCAA bracket, and
nearby daily scoreboards cover other verified tournament games. Both teams and
a confirmed tip time are required.

Only DraftKings games appear under Upcoming. Timestamped ParlayAPI quotes
remain the source for locks and grading. An exact-team ESPN DraftKings quote
can appear on a postseason card when no primary quote matches, but is labeled
display-only and can't enter the record. The refresh cadence is unchanged.
