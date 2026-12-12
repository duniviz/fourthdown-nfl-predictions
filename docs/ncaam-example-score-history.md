# Men's college basketball example score history

The board's optional whole-number score examples are display-only. Regular and ML projections, DraftKings lines, and graded picks stay unchanged. Each example is a previously observed NCAA Division I men's score pair, oriented to the forecast, within four points of both its projected margin and total. It preserves the winner and the cover/total side wherever the matchup has a verified DraftKings market. A display-only ESPN line is not used; the board suppresses examples for those matchups. If no matching pair is close enough, it shows no example.

The counts contain 53,823 completed scores from the same public regular-season and NCAA tournament compact archives used by the projections. The ending-season window is 2017–2026; the tournament archive currently ends in 2025. Duplicate games count once, conflicting duplicates and tied or invalid finals are excluded. The static file stores only anonymous score counts and source SHA-256 hashes.

Reproduce from the repository root:

    python -m tools.build_ncaam_scoreline_counts
    python -m unittest discover -s tests -p 'test_ncaam_scoreline_counts.py'
    node tests/test_ncaam_historical_scoreline_board.js

For an offline rebuild, pass the two compact CSV files to the same generator with --regular and --tournament.
