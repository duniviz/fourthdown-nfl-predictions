# NCAA matchup and recent-form accuracy tests

This is a research-only follow-up to the promoted [dated T-Rank and FBS pace inputs](ncaa-external-data-study.md). The tests use only completed earlier games with an eight-hour guard. Each result compares the same matchup sample for its two variants. No lines were inferred: these are outright winner tests, not ATS or under/over hit-rate tests.

## Men's basketball: three-point matchup features

The new ML features use the prior 12 same-season game boxes (minimum four per team) for three-point attempt share and accuracy, both made and allowed, with shrinkage for small samples. Model families, training history and other production ML features are unchanged. These inputs use box scores only; they do not assert shot distance or rim location.

| Ending season | Decided pairs | Current ML | Shot mix ML |
|---|---:|---:|---:|
| 2024 | 4,833 | 3,441 | 3,444 |
| 2025 | 4,857 | 3,466 | 3,463 |
| 2026 | 4,795 | 3,372 | 3,377 |
| All | 14,485 | 10,279 | 10,284 |

Five extra picks and a mixed seasonal result do not justify swapping live ML. Reproduce: `python -m tools.ncaam_shot_profile_study`. The 2026 archive has no NCAA tournament.

## Last three games: residual form

Instead of treating unadjusted hot streaks as strength, a challenger added a small correction for scoring margin relative to the team's pregame projection in its last three same-season games. It capped each residual at 25 points, shrank the three-game average with two zero-residual games, and took 25% of the home-minus-away correction. Football uses the existing Regular; basketball reconstructs the new Regular from the previous dated T-Rank snapshot where available, otherwise using the existing fallback.

| Sport | Decided pairs | Current Regular | Short form |
|---|---:|---:|---:|
| FBS | 1,743 | 1,222 | 1,218 |
| NCAAM | 15,038 | 10,728 | 10,719 |

The current models already weight recent form. Keep that and skip this additional correction. Lower average margin error in parts of the sample did not mean better winner picks. Run `python -m tools.ncaa_short_form_study --help` for the cache and archive arguments.

## Football: field position and kicking

Tested separate and joint additions to the pace ML on 1,921 matched FBS games from 2023–2025, using [SportsDataverse's ESPN drive files](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_cfb_drives). Starting field position uses team-tagged start text and rejects ambiguous direction. The kicking block uses standard field-goal make/miss evidence, not an overall special-teams rating or EPA.

| Model | Correct winners | Total error (points) |
|---|---:|---:|
| Pace ML | 1,341 | 12.806 |
| + Field position | 1,349 | 12.809 |
| + Kicking | 1,353 | 12.823 |
| + Both | 1,345 | 12.811 |

The above football study reports correct counts on all evaluation games, including any no-pick rows in the sample size; it's not a decided hit rate. Improvements were not consistent across seasons. The default analysis is reproducible with `python -m tools.fbs_field_kicking_study`. The separately defined 2026 forward holdout keeps the current total fixed for its kicking-margin comparison. These findings do not validate either spread or total picks against a bookmaker line.

**Separate 2026 check:** The kicking-margin variant missed five additional winner picks and corrected none on 621 decided pairs (429 vs. the pace baseline's 434). Field position also did not repeat its earlier gain (430 correct with 620 decisions). Keeping the incumbent. Reproduce: `python -m tools.fbs_field_kicking_study --years 2026`.
