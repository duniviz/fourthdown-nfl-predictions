# NCAAM ML: Ridge vs. boosted trees

**Keep the live 55% Ridge / 45% boosted-tree blend.** Evaluate 30%, 40%, 55%, 70%, and 80% Ridge weights on the same 2024–27 ending-season holdouts. Fit the production Ridge and boosted estimators once per season using all earlier seasons, then combine their independent predictions at each weight. Compare on the same pregame features, targets, and game pair. The 55% branch reproduces the production prediction path. This is a chronological recipe replay rather than reconstruction of each daily fit.

Ending years 2024–25 selected 55% Ridge for outright winner picks and 80% for lowest total MAE by only 0.0043 points (13.274 vs 13.278). That tiny totals advantage held for ending 2026 (13.938 vs 13.942), but flipped in the 2027 partial season (14.533 vs 14.525; 2,159 full final-game forecasts). The best current-season winner result in the grid, 70% Ridge, added five outright winners (1,664 vs 1,659 on 2,145 paired decisions), but gave back seven on the earlier validation games (8,119 vs 8,126 on 11,293) and worsened 2027 scoring-total error.

    python -m tools.ncaam_ml_blend_study --history-cache /tmp/replay-ncaam --output /tmp/ncaam-ml-blend-results.json

Research only. No score projections, sportsbook handling, or live weights changed. No evidence about against-the-spread or over/under hit rate.
