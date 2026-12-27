# NFL QBR and expected dropbacks scoring research — Dec 27, 2026

**Research only.** Do not change live totals, winners, spreads, or saved locks from this study alone. This is one useful candidate for the combined scoring review.

## Source freshness audit

Current NFL Regular scorer `live/generate.py` loads current-season PBP via `nflreadpy.load_pbp` on each forecast run and consumes EPA for pass/run plays. It does not use `xpass`, `pass_oe` or weekly ESPN QBR as team-score features. The existing free-feature report counts Next Gen passing rows but explicitly says they are availability checks, not team-scoring inputs.

- [PBP release](https://github.com/nflverse/nflverse-data/releases/tag/pbp): 2021–25 parquet assets updated Dec 17, 2026 UTC, 2018–20 Nov 28, current-year Dec 27 22:01:44. Current live v2 forecast generated Dec 27 16:06 UTC; expanded margin published Dec 26 19:05 UTC using week-15 PBP IDs on all eligible games. Game ML runtime metadata Dec 22 18:46 UTC, trained through week 15. These timestamps follow the historical rebuild, but old forecast metadata does not contain exact PBP asset hashes; do not infer exact byte-level source provenance.
- [ESPN weekly QBR release](https://github.com/nflverse/nflverse-data/releases/tag/espn_data): new parquet updated Dec 27 12:01:10 UTC. The [official nflreadr changelog](https://nflreadr.nflverse.com/news/) describes `nflverse_game_id`, `gsis_id`, historical game-team identity and nonqualifying rows. Current 2026 release has 619 rows, including 460 qualified from 230 games. Nonqualifying rows are excluded, not scored zero.
- [Next Gen Stats release](https://github.com/nflverse/nflverse-data/releases/tag/nextgen_stats): passing/rushing/receiving assets updated Dec 27 07:00–07:01 UTC. The existing research availability report generated Dec 27 16:14 UTC reports 502 passing rows; that count does not establish any production scoring effect. Latest current-season stats/PBP release includes ongoing week-16 results; the live pregame week-16 model should not retrain on them.
- **Raiders identity audit:** the 2018–19 schedule game IDs and teams use OAK, while new PBP possession teams use LV. All 32 initially excluded games were recovered after explicit OAK→LV normalization, with exact game ID, both team IDs, and final scores preserved. Historical readers joining raw possession-team names to schedule-team names should audit this alias. This study does not modify their code.
- Sources are distributed by [nflverse-data (CC BY 4.0)](https://github.com/nflverse/nflverse-data/blob/main/LICENSE.md); attribute ESPN QBR via nflverse. Only derived comparisons and model artifacts are saved here, not source records.

## Method

Rich baseline: prior five games' points for/against, EPA, success, plays, pass rate, pass/rush EPA (including defense), red-zone play share and CPOE; week and own/opponent histories. Require ≥3 finite prior games per feature. XPass challenger adds expected dropback rate/count, actual pass over expectation, early-down neutral-script versions (20–80% WP), offense and defense. QBR challenger adds weighted qualified QBR Total and Raw, points above expected per QB play, QB plays, opposing counterparts and qualifier dominance. It does not infer the upcoming starting QB from target-game participation.

Pregame timing: same-season strictly earlier completed weeks only. PBP score totals must reconcile to the schedule. Match weekly QBR to the exact NFLverse game, stable GSIS player ID appearing for that team, opposing team, week and ESPN event ID; require qualifying row and ≥10 QB plays. Exclude unqualified rows and incomplete/ambiguous evidence; no target rows, no target lines as features. Historical data may contain later source corrections, so this is research reconstructed from today's archive, not timestamped historical QBR snapshots. 4,729 qualifying QBR rows matched; 1,715 nonqualifiers excluded. PBP xpass/pass_oe relation confirmed on >99.98% of eligible plays.

Eight prespecified models (Ridge or 55/45 Ridge/HGB on baseline, xpass, QBR, or both). Fit each evaluation season from prior seasons only. 2022/23 tune-only MAE chooses Ridge-QBR and blend-combined; subsequent holdouts 2024–26 are never used to choose features. All models share the same 1,830 eligible-game source sample. 2024–26 had 593 held-out games and 590 non-push historical schedule-total references. Schedule totals are reference lines, not independently timestamped DK closing prices.

## Result: tune-selected Ridge + QBR

|Season|Games|Total error (MAE)|Historical line O/U hits|
|---|---:|---:|---:|
|2024|203|10.205 → 10.108|104 → 113 / 200|
|2025|211|10.665 → 10.435|103 → 106 / 211|
|2026 partial|179|11.143 → 10.860|84 → 85 / 179|
|Combined|593|10.652 → 10.451|291 → 304 / 590|

Exact archived DK quote matching (official source/identity/final, exact line timestamps before kickoff, same original forecast, no postgame backfill): apply candidate-minus-rich-baseline delta **once** to each genuine frozen score center. This tests incremental correction, not official frozen challenger predictions.

|Original model|Pairs|Total MAE|O/U hits|
|---|---:|---:|---:|
|Regular|60|12.174 → 11.798|23 → 26|
|ML selected model|43|11.833 → 11.327|17 → 17|

Xpass-only worsened all Ridge holdout total MAEs (aggregate 10.652→10.744) and O/U (291→280/590). Blend-combined tune selection reduces total MAE overall but loses 11 O/U hits in 2026 (90→79); not selected for production. The exact results JSON includes all variants/season and archive samples; no separate live model or changes to historical grades.

## Deployable shape (research artifact only)

`inference.py` is dependency-free, consumes existing schedule/PBP and optional weekly QBR rows; requires score-reconciled PBP and exact source identity, ≥3 prior finite metrics, and valid latest prior scheduled game with qualified QBR for prospective inference. `artifact.json` is the season-forward 2018–25 fit for 2026 (1,651 training rows), parameter arrays for the 27-feature baseline/45-feature challenger. `predict_delta` validates schema/target season and calculates original Ridge plus richer QBR prediction; returns delta only, no live publication. Fit once/season as tested (rebuild before future season), live inference needs only current-year PBP already available plus small QBR release; no fresh 9-season download or model fitting in frequent projection refresh. Fail closed if source stale/missing, model artifact malformed, latest match not available, or future/target-week data encountered. Provenance includes input hashes and prior-game IDs.

`artifact_check.py` verified all 179 2026 eligible holdout feature vectors and predictions via the pure stdlib implementation (max absolute feature error 1.42e−14, max prediction error 7.11e−15). Two remaining week-16 research-only future examples had exact week-15 source receipts. Do not treat those illustrative totals as actual production forecasts. Any future approved overlay must add its correction to the current total once, preserve original winner/ATS margins and simulation counts, not reapply existing regular-total-band-v1, exclude locked games, and log new variant/provenance. The combined FG/QBR review is separate.

## Reproduce

Install current repository dependencies or pandas, pyarrow, numpy, scikit-learn. Download free PBP 2018–26 parquet from nflverse releases to `pbp-YYYY.parquet`; save schedule archive as `schedule.parquet`, the repo's official lock/results JSONs as `game-official-pregame-locks.json` and `game-official-results.json` in the same directory. Weekly QBR is `qbr_week_level.parquet` from the ESPN release. Input SHA256s in results JSON. From this folder:

```
OPENBLAS_NUM_THREADS=2 python qbr_xpass_totals.py --pbpdir /path/cache --qbr /path/qbr_week.parquet --output results.json
OPENBLAS_NUM_THREADS=2 python artifact_check.py --pbpdir /path/cache --qbr /path/qbr_week.parquet --artifact artifact.json --verified inference-verification.json
python -m unittest -v test_qbr_xpass_totals test_inference
```

Use `--predictions` only to export local paired research forecasts for another experiment; not official locks. No production model, configuration or data feed is altered.

## Approved Regular-only production overlay

After reviewing the joint FG/QBR research, apply **only the QBR delta** to unlocked Regular team totals. It is capped at ±4 points, rounded to two decimals, added once to the already approved margin + band center; ML remains independent. The cap was replayed on the same untouched 2024–26 games: O/U 104→113/200, 103→105/211 and 84→84/179; all three total MAEs improved. 

Exact saved-DK comparison using the existing band's prior-week `training()`, plus archived preforecast provider/observation timestamps (not a final-only line): among the 60 exact Regular pairs, 27 qualified for reconstructed band correction and 33 correctly had no preforecast band quote. Uncapped band+QBR 24→27/60, MAE11.973→11.629. **Deployed ±4 cap:** 24→26/60, MAE11.973→11.687; among the 27 exact band-applied games, 12→14, MAE12.260→11.704. Final-lock-line-only proxy sensitivity (not exact forecast inputs): 27→27/60 and MAE11.882→11.618. See `band-results.json`, `band-capped-results.json`, reproducible `band_replay.py`.

The final starter-aware generator uses existing loaded PBP and optional weekly QBR, attaches compact identity/retrieval/feature/weight receipts only when both teams' recent completed prior-game inputs are qualified. The same in-memory player team-score preview and actual approved publisher apply the QBR once after existing band and margin overlays. The existing official lock lead (currently T30, stricter than T15) and all finalized lock statuses are excluded; no old history rows overwritten. Integer-margin simulation draws remain exactly the same even when band+QBR are combined. The band learner removes QBR correction from prior forecast centers before learning its own residual. Keep ML and frozen grades unchanged. Rollback for new forecasts: repository variable `FOURTHDOWN_REGULAR_QBR_TOTAL=off`.

No game-day training. The 2026 portable artifact is pinned to target season 2026, and the source freshness/qualifying-prior checks abstain until valid inputs are present. It fails closed when the schedule advances into the 2027 season until a new reviewed artifact is promoted. Refresh annually **after the prior regular season has completed**. From the research folder, download prior seasons into the existing input directory and run:

```
OPENBLAS_NUM_THREADS=2 python train_artifact.py --target-season 2027 --pbpdir /path/cache --qbr /path/qbr_week.parquet --output /tmp/qbr-total-2027.json
```

This exporter refuses an incomplete latest regular season, uses only earlier seasons, and writes only the specified research artifact. Review checksums, holdouts and provenance, then explicitly promote a validated artifact to `live/qbr_total_weights.json`; do not automatically alter production selection from new data. The regular weekly model refresh does not expire the 2026 artifact during that season.

Offline end-to-end verification used actual current-year PBP, weekly QBR, schedule, and original local official archive copies with a fresh **isolated test generation**, never an actual published forecast. Two eligible future games produced exact preweek source receipts; both approved margin/band/QBR entrypoints and the player team-score in-memory preview returned identical final forecasts. For both, the 10,000-draw winner and spread counts were identical to the existing band center, with live-format DK lines. All 134 pre-existing history rows and 114 official lock records remained unchanged. No example test projections are published as actual live forecasts.

Annual exporter verification recreated the exact 2026 artifact coefficient arrays from 1,651 2018–25 completed-history samples. A trial 2027 export was correctly refused with 236/272 2026 regular-season games final, and produced no artifact.
