# Comparable projected plays and NFL totals (December 28, 2026)

Research only; no production changes. Source: free [NFLverse PBP](https://github.com/nflverse/nflverse-data/releases/tag/pbp), 2018–2026, through Week 16 complete games at extraction. 2,349 games reconciled to final score. Offensive scrimmage plays = pass/run/kneel/spike with valid team identity. Actual plays +0.332 correlation with final total; prior-only estimated plays +0.114. Actual 125-play games: 107, average 45.30. Games with estimated 123–127 plays: 1,071, average 44.91. Actual pace is descriptive, never a pregame predictor.

For each target week, reconstruct blended opponent-aware expected plays and points per play using only earlier weeks, last 12 games with 0.85 recency decay and previous season 0.5 weighting. The baseline proxy is the simple prior PPG total plus the 50% PPP correction capped ±4. Compare 27 neighbor variants using expected pace alone, pace and matchup PPP, or residual conditional on pace and PPP: nearest 30/60/120 prior games and 25/50/100% extra blend, new term capped ±4. Select on 2023 O/U hit rate with MAE no worse than incumbent; test later 2024–26 without retuning. The selected nearest 30 prior games pace-only, 25% blend, added 4 tuning hits but worsened holdout 400→393/778 and dropped exact reconstructed Regular PPP overlay 34→29/75. ML overlay 32→32/75 but MAE worsened. No additional correction promoted; #807 remains unchanged.

Reproduce with the same public parquet files named `2018.parquet` etc. and original frozen weekly report:
```sh
python tools/nfl_similar_pace_study.py --data /path/to/pbp --out /tmp/results.json
```
This is a reconstructed historical replay, not original pregame picks; actual outcome inclusion and exact lines are matched. No current lock or simulation was modified.
