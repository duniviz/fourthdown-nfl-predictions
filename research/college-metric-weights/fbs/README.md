# FBS feature-weight experiment, Dec 12 2026

**Recommendation: no live changes.** Feature-family reweights did not earn selection in development. A different Ridge/boosted blend nudged 2025 winners in the right direction, but did not repeat in 2026. Direct Regular weights performed worse in both held-out years. No authentic comparable archived DraftKings locks were available for spread/O/U grading.

## What was tested

Same all-history 2001+ Ridge/HistGradientBoosting models, seven-season recency weighting, settlement cutoff, pace eligibility/fallback, and model inputs as live. Ridge group scaling is applied **after standardization**, and a weight w gives penalty alpha/w in standardized units; it is not a probability or a literal 3× predicted effect. Each of recent scoring/form+Elo, advanced EPA/success, and drive pace was tested separately at weight 0.35 or 3.0 vs 1.0 live. Availability/coverage flags kept their original weights. Boosting estimator was unchanged. Also tested the live 55% Ridge blend against 30% and 80%. Regular margin tested 30%, 50%, 70% (live), 90% and 100% recent scoring vs complementary Elo; total and home allowance unchanged.

Labels were available before each year-start fit. Selection used only 2023/24, prior to checking 2025 and 2026. ML margin and Regular margin were chosen by more correct winner calls (no-pick not a correct call); margin error broke ties. ML total was chosen by lower total error. Among all variants, dev chose **80% Ridge for margin, 30% for total, neither feature-family adjustment**, and **90% scoring / 10% Elo for Regular**. Both the trained fallback and pace blend at the live setting were exactly verified against production predict() in the run.

## Held out

| Season | ML paired winners, live → challenger | Regular paired winners, live → challenger | ML mean absolute total error |
|---|---:|---:|---:|
| 2025 | 571 → 576 / 808 | 576 → 567 / 806 | 12.783 → 12.783 |
| 2026 | 554 → 554 / 774 | 549 → 534 / 773 | 12.546 → 12.552 |

Full annual/target error and per-feature dev ablation results are in the JSON. No-picks excluded only from paired winner rates. Holdouts recreated season-forward test fits, not the exact full schedule of live retraining. The eight-hour cutoff is conservative relative to game completion but retrospective source corrections may exist. Score error and winner results aren't verified ATS or total hit rates.

## Reproduce

From the FourthDown repository root:

```bash
python -m pip install -r college/requirements.txt
D=research/college-metric-weights/fbs
H=research/training-history/fbs
W=$(mktemp -d)
bash "$H/fetch_fbs_history.sh" "$W/cache"
(cd "$W" && sha256sum -c "$OLDPWD/$H/fbs_history_input_sha256.txt")
PYTHONPATH=".:$D:$H" python -m unittest -v test_fbs_feature_weights
PYTHONPATH=".:$H" LOKY_MAX_CPU_COUNT=2 python "$D/fbs_feature_weights.py" --cache "$W/cache" --output "$W/fbs_feature_weights_results.json"
```

Public sources: [CFB schedules](https://github.com/sportsdataverse/cfbfastR-data/tree/main/schedules/csv), [SportsDataverse matchup features](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/cfb_matchup_features), and [pace drives](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_cfb_drives).
