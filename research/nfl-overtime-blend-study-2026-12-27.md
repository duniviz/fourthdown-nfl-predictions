# NFL exact-seeded overtime and score-distribution blend study — Dec. 27, 2026

**Research only: keep the live scoring simulator unchanged.** This is a second experiment using the same source-available chronological weeks as the full drive event replay; it is not an independent new heldout dataset.

## Method

- Same 1,554 reconciled completed regular-season games, 33,521 drives, 2021–26 Week 15 cutoff; all fits use prior weeks only. [Full data/methodology](./nfl-drive-event-study-2026-12-27.md).
- Exact current seeded Python Regular and browser JavaScript ML score draw algorithms, 10,000 per game, and identical regulation draws between baseline and OT challenger. The OT variant modifies **only tied regulation draws** via a separate deterministic RNG. In the 2025 regular season, both teams can receive an overtime possession opportunity under the 10-minute limit ([NFL rule change](https://operations.nfl.com/rules-officiating/featured-rules)); this challenger samples same-era prior completed overtime score increments, uses earlier-era outcomes as eight effective prior games and symmetrizes the pairs. It does not simulate the rules play-by-play. Example new-era sample: 0 completed new-regime OT games before 2025 week 1; 14 by 2026 week 1; 28 before 2026 week 15. No future OT result is used.
- Five fixed distribution mixtures: 0%, 25%, 50%, 75%, 100% event draws vs the exact seeded normal with the same OT treatment. A mixture consists of 10,000 sampled complete score pairs at the specified proportion, not inconsistent market-specific probabilities. Outcome distributions and team score forecasts are centered on the same prior-week points; for archive, the exact saved Regular/verified ML points are used. Mean score blending was not selected because an older frozen production-score tuning set is unavailable.
- Select the event fraction using 2023 alone: average winner/spread/total three-outcome Brier, total-only Brier (lower better), and O/U hit rate (excluding pushes/equal simulated sides). None selected a mixture: all favored 100% event. The 2024–26 games were untouched by this choice.
- Direct saved receipts are separate, timestamp and model evidence validated; exact baseline recovered 15/15 original winner receipts (both Regular and ML), and 1/1 original total receipt for each.
- Week-block bootstrap 95% intervals describe paired Brier differences; they are exploratory, not a proof of profitability.

## Tune-only results (2023, 270 games)

| Event fraction | Winner Brier | Spread Brier | Total Brier | O/U hits |
|---:|---:|---:|---:|---:|
| 0% | 0.45881 | 0.56114 | 0.53145 | 130/268 |
| 25% | 0.45978 | 0.56123 | 0.52925 | 137/268 |
| 50% | 0.45950 | 0.55996 | 0.52906 | 137/268 |
| 75% | 0.45996 | 0.55979 | 0.52838 | 139/268 |
| 100% | 0.46057 | 0.55918 | 0.52690 | 143/268 |

All three selection criteria chose 100% event. No holdout-based reselection.

## 756 untouched holdouts: baseline, OT-only, and selected event

| Metric | Exact Normal | Exact Normal + OT | 100% Event + OT |
|---|---:|---:|---:|
Winner hits | 479/753 | 478/752 | 481/753 |
Spread hits | 349/745 | 344/745 | 347/744 |
Game total hits | 370/753 | 376/752 | 375/753 |
Individual team points MAE | 7.52895 | 7.52699 | 7.53032 |
Home team MAE | 7.56025 | 7.55829 | — |
Away team MAE | 7.49765 | 7.49570 | — |
Total MAE | 10.47375 | 10.47165 | 10.49548 |
Winner Brier | .45924 | .45844 | .45774 |
Spread Brier | .55179 | .55051 | .54930 |
Total Brier | .51880 | .51848 | .52310 |
Final tie probability | 2.670% | 0.179% | 0.227% |

Actual final ties 0.397%. Exact OT-only paired outcomes: winners 478→478 of 752, spread 349→344 of 745, O/U 370→376 of 752. Winner Brier change -0.000797 (week-block 95% CI -0.001103 to -0.000408); spread -0.001274 (-0.002472 to -0.000151); total -0.000318 (-0.000718 to +0.000078). Reducing unrealistic ties is real, but cover-hit rate dropped and the total Brier interval crosses zero.

## Per-season holdout (exact normal → OT-only → chosen 100% event)

| Season | Winner Brier | Spread Brier | Total Brier | O/U hits |
|---|---|---|---|---|
| 2024 | 0.45444 / 0.45339 / 0.45259 | 0.55664 / 0.55444 / 0.55317 | 0.52932 / 0.52884 / 0.53468 | 123/261 / 127/261 / 132/261 |
| 2025 | 0.46021 / 0.45942 / 0.45993 | 0.53921 / 0.53913 / 0.53869 | 0.50315 / 0.50302 / 0.50524 | 144/269 / 146/269 / 139/269 |
| 2026 | 0.46375 / 0.46324 / 0.46118 | 0.56121 / 0.55960 / 0.55751 | 0.52522 / 0.52486 / 0.53094 | 103/223 / 103/222 / 104/223 |

Chosen event total Brier worsens in **every** holdout season. Unselected 25/50/75% mixtures also worsen aggregate total Brier (.51944/.52082/.52192 vs exact current .51880) and do not justify selecting after the fact.

### Exactly paired O/U hit-rate changes

| Season | OT-only hits | 95% conditional hit difference (pp) | Selected-event hits | 95% conditional hit difference (pp) |
|---|---|---|---|---|
| 2024 | 123→127/261 (+4) | [-0.314, 1.533] | 123→132/261 (+9) | [-0.350, 6.231] |
| 2025 | 144→146/269 (+2) | [-0.910, 1.468] | 144→139/269 (-5) | [-5.866, 2.518] |
| 2026 | 103→103/222 (+0) | [-0.878, 0.878] | 103→104/223 (+1) | [-3.383, 4.119] |
| All | 370→376/752 (+6) | [-0.149, 1.263] | 370→375/753 (+5) | [-1.612, 2.881] |

The conditional exact paired-sign interval uses the discordant outcomes (Clopper–Pearson interval scaled by discordant proportion). This is not week-cluster adjusted, unlike the probability-Brier block bootstrap. All hit-rate intervals include zero, even before accounting for within-week dependence. There is no demonstrated repeatable hit benefit.

## Verified pregame archived score centers

| Model / study | Winner hits | Spread hits | Total hits | Winner Brier | Total Brier | Team point MAE |
|---|---:|---:|---:|---:|---:|---:|
Regular exact (54) | 35/53 | 30/54 | 19/54 | .43238 | .58970 | 8.10448 |
Regular + OT | 35/53 | 30/54 | 19/54 | .43300 | .58825 | 8.09930 |
Regular chosen event | 35/53 | 26/54 | 22/53 | .43317 | .59648 | 8.10620 |
ML exact (37) | 19/36 | 19/37 | 15/37 | .51047 | .55642 | 7.92487 |
ML + OT | 19/36 | 19/37 | 15/37 | .51163 | .55542 | 7.92676 |
ML chosen event | 19/36 | 19/37 | 14/37 | .50993 | .55951 | 7.92709 |

No actual quoted individual team-total locks: only individual team scoring MAE, not a fabricated team-total bet-hit rate. Archive challenger draws are research replays, not saved pregame predictions. The archived Regular and ML winner Brier worsened with OT-only and no hit gains, although total Brier improves slightly.

**Decision:** No production promotion. The full event distribution is realistic but weaker in total calibration. OT-only helps broad winner/spread probabilities but reduces paired spread hits, yields no archive hit gains, and worsens winner Brier for both saved forecast centers. Keep both challengers in the Lab; the evidence does not support replacing either live scoring model or the canonical score draws. No historical edits.

Reproduce: `python -m research.nfl_overtime_blend_study --cache /optional/local/pbp_cache`. See [full JSON aggregation](./nfl-overtime-blend-study-2026-12-27.json).

