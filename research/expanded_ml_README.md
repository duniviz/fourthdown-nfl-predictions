# Expanded ML experiments (research only)

These standalone experiments never replace the current models or change the forecast/capture schedules. They deliberately exclude unverifiable historical injuries, weather, starter availability or other fields without as-of parity.

- NFL game context: `python -m research.nfl_game_context_shadow --output /tmp/nfl-game.json`. Strict earlier completed weeks; score/context controls and additional lagged play-by-play inputs when available. Missing sources are reported instead of inventing historical values; real-source PBP replay still needs verification.
- NFL props: generate training rows with `python -m tools.refresh_weekly_player_ml_data --start 2023 --output /tmp/player-training.csv`, then `python -m research.expanded_player_feature_lab --start 2023 --input /tmp/player-training.csv`. Tests all complete feature groups together, including QB workload, on equal rows. Full source replay still needs verification.
- NCAAF: `python -m tools.fbs_rich_replay --fetch --holdout 2025 --holdout 2026`. Broader pregame matchup features and optionally validated dated FPI; reports paired score error, not sportsbook accuracy. Separate experiment, no live locks.
- NCAAM: `python -m tools.ncaam_omr_shadow` in an **isolated checkout**. Combines prior-game rolling score, opponent efficiency, shot matchup, recent form and variability. Requires eligible same-event locked odds and exact forecast cutoff, and writes only a separate research sidecar. It must not run in the production writer queue.

The manual **Expanded ML research (isolated)** Action runs one study at a time and uploads results only. The PR check runs safety tests. No automatic workflow or production dependencies are introduced. A weekly research review should first verify source coverage and actual new games, then compare newly frozen forecasts without treating old replay results as new evidence. No promotion based only on a lower average retrospective error.
