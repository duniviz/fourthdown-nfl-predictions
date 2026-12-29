# NFL pace × points per play: direct totals replay (2026-12-28)
Source: nflverse game schedules and play-by-play, regular-season games, 2018–2026 through Week 16 completed games; immutable FourthDown official-lock report. Scrimmage play = valid offense/defense team with pass, run, qb_kneel or qb_spike. Team final points include defensive/special-teams points; not pure offensive EPA. Use last 12 prior regular-season games weighted by 0.85^(age) and 0.5 for previous season. Match each offense's play rate with opponent plays allowed (50/50), combine offense points/play and opponent points allowed/play (50/50). Forecast = each team's expected plays × blended points/play, then sum.

## Historical benchmark
2023 tuning context: simple points/game blend vs PPP 134/270 vs 133/270 total hits. Untouched 2024 146/269 vs 147/269, 2025 141/272 vs 140/272, 2026 117/236 vs 116/236. 780 held-out games. Total MAE 10.0038 vs 10.0020 (2024), 10.8413 vs 10.8414 (2025), 11.1479 vs 11.1395 (2026). No substantial improvement versus a simple scoring-rate baseline.

## Official-lock counterfactual (Weeks 11–16, 74 exact comparable totals)
Full candidate vs incumbent: Regular 27/74 → 36/74, ML 26/74 → 36/74. Full PPP candidate MAE 11.159 vs Regular 11.513, ML 11.691. Same exact observed line, actual score, prior-only reconstructed candidate, not a newly frozen challenger. Spread performance worsened.

Bounded Regular 50% blend (maximum ±4 total points): 27/74 → 33/74, MAE 11.513 → 11.303. Early Weeks 11–13 12/34 → 15/34, late 14–16 15/40 → 18/40. Equivalent ML blend 26/74 → 32/74, but intentionally not promoted in this first change to isolate comparison. 25/75/100% were examined retrospectively; 50% is a conservative fixed choice, not asserted optimal. Mark approved Regular totals-only production after evidence. Future unlocked games only, source must reconcile official final score and valid source chronology from 12 completed earlier games. Rollback FOURTHDOWN_REGULAR_PPP_TOTAL=off. Both score centers move together; sampled integer margin and winner/spread draws stay identical. The player team-scoring link explicitly uses pre-PPP incumbent score, ensuring this deployment does not modify tested player formulas.

The 74 games are small and retrospective; improvement may not sustain. Continue evaluating official prospective receipts and do not claim calibrated betting probability.

Tonight's example from prior 12 weighted games: Detroit expected 61.655 plays × .425505 PPP = 26.24; NYG 62.985 × .343700 = 21.65; 47.883 total. This example was never backfilled into the official lock.
