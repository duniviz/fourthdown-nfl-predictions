# FourthDown feature screen — December 12, 2026

These are offline challenger screens. No projected scores, live model weights,
DraftKings lines, grading rules, or simulations were replaced. A lower score
error by itself is not evidence of better spread or total picks.

## NFL

- **Offensive-line continuity:** Build a prior-only proxy from the usual five
  linemen's missing snap shares in the last completed game; cross it with the
  opponent's defensive sack rate. A Ridge challenger lost 5, 3 and 2 winner
  calls in the 2024, 2025 and 2026 windows (208, 208 and 129 paired games;
  one 2026 tie). Margin error worsened in all three. On the 34 compatible
  frozen Regular forecasts, transferring the candidate adjustment changed no
  winner, spread, or total decisions (23/34, 14/34, and 13/34 respectively).
- **Reassigning workload:** A rule triggered when a high-volume player missed
  the last game. The inferred missing player reappeared in 62 of 212 cases.
  Short-target and goal-line workload error worsened in all five test
  seasons; ordinary carry error improved in 2025 and 2026 but worsened in
  2022–24. This does not rule out modeling roles with *confirmed* inactives.
- Data: [nflverse play-by-play and snap-count releases](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html).
  Neither challenger's absences are verified target-game injuries.
  [Reproducible NFL screens](../research/nfl/matchup-feature-check/README.md).

## FBS

Tested opponent-adjusted context from first/second-down success and explosive
pass rate alongside the current pace ML model, with inputs from completed
games and earlier-season training. Across 1,678 paired 2023–26 games, the
explosive-pass model added one winner overall but lost one in the latest
456-game window (318 vs 319). Early-down success lost one winner on 1,677
common decisions; both together lost two on 1,678. In 2026 the early-down and
combined versions went 313 and 311 vs 319. The combined margin error moved
from 12.335 to 12.293 points, while total error worsened slightly. No matched
verified DraftKings locks for these games; no spread or total hit claim.
Data: [SportsDataverse college football team and situational splits](https://github.com/sportsdataverse/cfbfastR-cfb-data).

[College football replay and inputs](../research/ncaa/fbs-matchup-check/README.md).

## NCAAM

Tested whether a team's offensive rebounding and free-throw drawing rates
help more when matched to what its opponent allows. The challenger added
three winners in 15,535 paired decisions across the four holdouts. On the
latest (partial) 2026–27 season it went 740 vs 742 on 1,059 paired decisions.
Mean total error improved 13.459 to 13.417 points overall, too small to
promote without better market evidence. Nine qualifying current-season
spread and total locks are insufficient. Rim defense and verified absences
were not evaluated in this experiment. [Reproducible basketball study](ncaam-possession-matchup-study.md).

## Simulation confidence replay

Run from the repository root with Python and Node:

```sh
python -m tools.audit_locked_simulations --output /tmp/locked-simulations.json
python -m unittest discover -s tests -p test_audit_locked_simulations.py -v
```

This replays the current 10,000-draw samplers using archived pregame forecasts.
College spread and total simulations use the exact saved DraftKings markets.
NFL additionally requires a matching final and line; selected ML forecasts
need timestamped evidence of publication before capture. Push probability is
graded separately. This is not a receipt of what a website visitor saw.

On the audited files, NFL covered 34 Regular winner and 30 Regular pairs for
each of spread/total; ML had 15 winner and 13 for each of spread/total. The
NCAAM sample was eight winners and nine in each of spread and total for each
model. FBS had zero qualifying locks. Bins with observations are reported,
including how many predictions contributed. Do not interpret these bins as
proof of calibration or tune a new probability mapping on these samples.
