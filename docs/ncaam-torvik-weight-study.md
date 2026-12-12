# NCAAM Regular: how much weight should Torvik get?

**Keep the 35% live blend.** We tested 0%, 15%, 25%, 35%, 50%, 65%, 80%, and 100% using the same existing ratings, opponent adjustment, and strictly prior snapshots. We chose weights on ending seasons 2023–25, then separately evaluated ending 2026 and the 2027 season to December 12. The published 35% branch was reproduced on all 15,227 matched games. When a rated pair is missing, all weights retain the same production fallback. A 0% policy removes Torvik but keeps the opponent-adjusted side when that branch has both ratings.

The earlier data selected 35% for winners, and 25% for total-point error by less than 0.01 points. The latter did not repeat:

| Holdout | Dated-rated games | Total MAE at 35% | Total MAE at 25% |
|---|---:|---:|---:|
| 2026 | 3,516 | 13.958 | 13.981 |
| 2027 partial | 1,067 | 13.437 | 13.462 |

On current matched decisions, 25% also hit 785 winners vs. 791 for 35% on 1,057 comparable picks. At 100%, average margin error improved from 9.434 to 9.232 points in 2026 and 10.745 to 9.738 in the 2027 partial season, but total errors worsened and current winner picks fell four. This is a reason to test spread-only forecasts with saved pretip DraftKings lines, not evidence of improved spread hits.

Source: [free Torvik Time Machine](https://barttorvik.com/timemachine.php). Date-only historical games use the prior game calendar day; current game lookups use prior Central dates at the pretip cutoff. The archive does not reconstruct historical network failures. Report includes exact source hashes, paired decisions, raw prediction errors, and whole slate results including fallbacks.

    python -m tools.ncaam_torvik_weight_study --torvik-cache /tmp/replay-torvik --history-cache /tmp/replay-ncaam --output /tmp/torvik-results.json
    python -m unittest discover -s tests -p 'test_ncaam_torvik_weight_study.py'

Research only: no live changes or bookmaker performance claims.
