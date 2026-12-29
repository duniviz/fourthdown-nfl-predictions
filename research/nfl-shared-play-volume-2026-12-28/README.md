# Shared offensive play volume (2026-12-28)

Research-only historical proxy. Source: free nflverse PBP and schedules.
The tested data are play-by-play 2018–2026, through the completed Dec 27 slate.
For reproduction use the nflverse-data release assets `pbp/play_by_play_{season}.parquet`, `schedules/games.parquet`, and `players/players.csv`. Save the PBP files under `pbp-{season}.parquet`, schedule as `schedule.parquet`. The optional official-lock replay uses the immutable data/weekly-card-comparison.json snapshot read on 2026-12-28, requiring exact actual PBP value and unique roster display name. No current game stats enter predictors. The current roster mapping is used only to identify retrospective rows, not in model inputs.

```
python -m tools.nfl_shared_play_volume_study --data /path/to/cached-nflverse --out /tmp/play-volume.json --weekly data/weekly-card-comparison.json --players /path/to/players.csv
python -m unittest discover -s tests -p test_nfl_shared_play_volume_study.py -v
```

Dependencies: pandas, pyarrow, numpy, scikit-learn. Team and player histories update only after each entire completed week. Use actual targets only to evaluate observed player opportunities; this does not evaluate availability or zero-opportunity appearances. Current regular and ML implementations remain unchanged. Offensive play count includes valid scrimmage plays, kneels and spikes; pass/rush totals are based on PBP flags. The predicted team volume uses a conservative prior-offense/opponent-defense blend; the model does not yet simulate jointly conserved plays, player targets and team points. The aim is to test the incremental input before incorporating it into a coherent drive and player opportunity simulation. Player role shares are approximate, based on prior averages and observed team opportunities. No official-lock rewrites, no auto-promotion.

Prospective plan: freeze the candidate beside the incumbent on exact eligible future pregame IDs and timestamps, derive opponent-aware pace from only previous completed weeks, attach the exact quote, and grade same-line both-model outcomes weekly. Require sufficient repeated paired evidence, non-worse hit rates and stable point error before promotion. This study intentionally has no active workflow or new deployment.
