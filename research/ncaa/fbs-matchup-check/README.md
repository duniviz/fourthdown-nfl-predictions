# FBS early-down consistency / explosive pass replay

**Decision:** Keep current live Regular and ML. No candidate earned promotion. Games without comparable verified DraftKings locks cannot support spread or totals hit-rate claims.

## Reproduce

Run from the FourthDown repository root:

```bash
python -m pip install -r college/requirements.txt
D=research/ncaa/fbs-matchup-check
W=$(mktemp -d)
bash "$D/fbs_new_fetch.sh" "$W/cache"
(cd "$W" && sha256sum --check "$OLDPWD/$D/fbs_new_input_sha256.txt")
PYTHONPATH=".:$D" python -m unittest -v test_fbs_new_replay
PYTHONPATH=. python "$D/fbs_new_replay.py" --input-dir "$W/cache" --output "$W/fbs-check.json"
```

The check may report drift because public sources revise rolling files. Do not silently compare a later file with this report as if bytes were identical. Snapshot model code uses Python 3.12.16 and scikit-learn 1.8.0. No external uploads are needed.

## Sources

- FBS schedule CSVs, 2001–26: <https://github.com/sportsdataverse/cfbfastR-data/tree/main/schedules/csv>.
- Existing model's 2014–26 [pregame advanced matchup features](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/cfb_matchup_features), plus [pace drives](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_cfb_drives).
- Challenger input 2014–26, separately from the existing advanced features: [ESPN situational team-game advanced boxes](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_cfb_adv_situational) column `EPA_success_early_down_rate` and [team advanced boxes](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_cfb_adv_team) column `EPA_explosive_passing_rate`, with their drive/play count coverage thresholds.
- [Metric definitions](https://github.com/sportsdataverse/cfbfastR-cfb-data/blob/main/DATASETS.md) and [pass-explosiveness denominator notes](https://js.sportsdataverse.org/docs/cfb/reference/loaders).
- Pricing receipts: FourthDown `research/ncaa/live/college-football/2026.json` at tested commit. Archive contains an early Army–Navy quote only. No qualifying game in this replay has a verified final pregame lock.

## Method and limits

As-of Dec 12, 2026 18:53 UTC, train identical live 55% Ridge / 45% HistGradientBoosting blends and same seven-season half life per test year, on completed seasons before each holdout. Repeat across 2023–26. Both models get live score/Elo/form, EPA/success and pace features; the challenger appends early-down rates, explosive passing, or both. Challenger stats use last eight completed FBS games in the same season, with eight-hour production cutoff and minimum three valid games from both sides. Per side/game, the opponent's previously estimated offensive/conceded rate is removed, then shrunk toward the fixed .45 early-down/.14 explosive-pass priors. No target-game values enter model features; perturbation, missing-history, and eight-hour tripwires passed.

This is a year-ahead replay, not a claim that it reproduces production's exact weekly retrains or frozen forecasts. Comparison only consists of games where live drive pace is eligible and both challenger metrics have adequate histories (1,678 of 3,172 completed in the four holdout seasons). Candidate stats from public game summaries can change after corrections, and the eight-hour cutoff is an availability proxy, not a historical ingestion log. No availability, injury, or bowl-opt-out metric was tested in this experiment.

## Result

| Input | Correct winner calls, same decisions | 2026 correct (456) | overall mean absolute margin error | overall mean absolute total error |
|---|---:|---:|---:|---:|
| Current live pace ML | 1,195 / 1,678 | 319 | 12.3346 | 12.7989 |
| Early-down success | 1,193 / 1,677 (paired baseline 1,194) | 313 | 12.3105 | 12.8114 |
| Explosive pass rate | 1,196 / 1,678 | 318 | 12.3172 | 12.8087 |
| Both | 1,193 / 1,678 | 311 | 12.2934 | 12.8081 |

The best numerical margin improvement was .041 points, and that same version lost eight winners in 2026. Explosive passes gained one decision overall (9 corrections, 8 regressions). The numbers do not support trading model stability for added complexity.
