# Expected-opportunity context research

Research-only NFL player context experiment. Inputs are nflverse game/player histories and depth charts plus ffopportunity's fixed v1.0.0 model (2006–2020 training; expected outputs calculated on completed plays only). FF opportunity is CC BY-SA 4.0; source attribution is recorded in aggregate report. Never publish raw source files or write production projections.

`python -m pip install 'pandas>=2.2,<3' numpy pyarrow scikit-learn`

`python -m research.player_opportunity_context.run --work-dir /tmp/player-opportunity-context --output /tmp/player-opportunity-learning-latest.json`

The runner fetches full historical player histories from 2016 through the last completed season, expected stats and depth charts from 2021 onward. It excludes target-date and nonfinal games; no current-week actuals enter a forecast. Historical chart rank is lagged, current dated chart separately evaluated. Candidate selection is fixed to 2024; 2025 onward holdouts are preserved. The separate recent-week research refit trains on strictly earlier weeks, and does not change selected feature groups based on the week being measured. Eligible observed players have at least three prior games and nonzero recent opportunity. This is not an exact frozen live forecast or a betting return assessment. The `--reuse-cache` option is only for deterministic local replay.

Tests: `python -m unittest discover -s tests -p test_player_expected_context_lab.py -v`.

A Tuesday research-only workflow publishes the aggregate report into `lab/data/player-opportunity-learning-latest.json`. If no regular-season games finished in the last ten days, it skips. There is no change to either regular or ML production selector, no added odds polling, no auto-promotion and no claim of prospective locked picks.
