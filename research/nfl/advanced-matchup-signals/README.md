# Free advanced NFL matchup signals — Dec 28, 2026

**Independent research only.** No paid APIs, proprietary Covers/Dimers predictions, or scraping behind paywalls. Sources: free [nflverse PBP](https://github.com/nflverse/nflverse-data/releases/tag/pbp), [PFR advanced stats via nflverse](https://nflreadr.nflverse.com/reference/load_pfr_advstats.html), [FTN Data via nflverse](https://nflreadr.nflverse.com/reference/load_ftn_charting.html) (CC BY-SA 4.0), [PFR snap counts via nflverse](https://nflreadr.nflverse.com/reference/load_snap_counts.html), [injury reports via nflverse](https://nflreadr.nflverse.com/reference/load_injuries.html), [schedule](https://github.com/nflverse/nfldata). NFLverse source attribution and FTN attribution retained; results distributed as derived research, not proprietary raw feed redistribution.

## Inputs and safeguards

- PFR per-game quarterback pressured, blitzed, and sacked counts normalized using PBP dropbacks. Opposing QB's pressure-allowed counts proxy defense-generated pressure rather than summing defenders, which could double-count. Also test PFR bad throws and receiver drops per pass attempt separately.
- FTN motion, play-action and RPO play shares and conditional offensive/defensive EPA; merge exact game ID/play ID, deduplicate ambiguous keys, require ≥75% matched eligible plays. Pool event counts over previous six observed games, require at least three prior games and enough qualifying plays. FTN interception-worthy throws, drops, catchable passes per pass attempt, offense and defense. These are charting labels not actual turnovers. Coverage begins 2022.
- Kickoff-specific first scrimmage field-position proxy, kickoff return yards, touchbacks, receiving and coverage counterparts; separate from prior general field-position experiments. Uses team on receiving end only when the return team and possession team agree. Post-2024 games are evaluation seasons, so era-specific effects may shift.
- Injury reports: explicitly timestamped before kickoff only, same historical ID match through stable PFR→GSIS crosswalk; use prior six team games to weight Out/Doubtful players with established prior OL/secondary/front snap share; nonlinear cluster term for multi-starter absences. Never use target-game snap counts or actual starter identities. No salary-contract adjustment; no 2025–26 injury evidence if source timestamps absent.
- Base is independently reconstructed rich prior-week form, raw/QB power and competitive-play model, not identical FourthDown production. Each individual experiment is paired on its own complete feature coverage; combined five groups test every one of 32 subsets on common coverage. Source PBP reconciled to completed final scores; no target-week stats. Direct logistic winner plus separate Ridge margin/total. Train before evaluation season, pick separately for hit rate, Brier or error using only designated tuning years; 2024–26 held out except timestamped injury (2023–24). Historical schedule lines are grading references; exact archive uses pregame identity/quote and selected ML proof. Frozen replay applies only candidate-minus-research-base delta, not observed live challenger data.

The second pass added 25%, 50%, and 75% candidate-minus-base interpolation to the full-add setting. The combined experiment has 125 variants (32 subsets including baseline, 31 × 4 nonzero weights). Individual tests each have five variants. Weights selected using only earlier tuning seasons; 2024–26 results are diagnostic because the full-add holdout had already been inspected. No promotion selection is made from that sample.

## Results

|Group/selected objective|Historical held-out result|Exact saved-pick result|
|---|---|---|
|Pressure (winner, 75%)|403→398/618|Regular winners 45→48/67; ML 28→29/50|
|Scheme (winner, 50%)|284→286/456|Regular winners unchanged, ML lost one|
|PFR throw quality (winner, 75%)|403→407/618|Regular 45→46/67; ML 28→26/50|
|FTN turnover quality (winner, full)|391→390/618|Regular 45→48/67; ML unchanged|
|Kickoff context (winner, 75%)|401→410/614|Saved outright winners unchanged; historical Brier worsened|
|Combined (ATS, 75% scheme + turnover)|219→227/449|Regular 32→31/61; ML 22→22/46|
|Combined (O/U, full scheme + throw quality + turnover quality + kickoff)|217→218/457|Regular 22→26/62, ML 19→21/47|
|Unit injuries|No candidate selected by tuning|No eligible 2025–26 timestamped source or exact archive evidence|

The combined total pick challenger has the most useful saved-line case: Regular total MAE 12.058→11.980; ML 11.917→11.541. However broad held-out total MAE worsened (10.896→11.388), 2026 O/U fell from 69 to 63, and smaller weights did not recover 2026 hit rate. Pressure and throw-quality variants traded wins and misses; unit injury full add lost 6 winners, 8 spreads and 6 totals on 433 eligible 2023–24 games. Historical generalization and exact archive results remain mixed; no validated live change, retain data and results for prospective research.

All inputs were obtained from public, free release assets, no API key or payment. FTN match counts 33,674 (2022), 33,963 (2023), 33,470 (2024), 32,941 (2025), 27,988 (2026 partial). PFR pressure and bad-throw coverage from 2018. All source hashes, coverage, individual results, every weighted candidate and selected-variant exact replay in results.json.

## Reproduce

Download the following free files from `https://github.com/nflverse/nflverse-data/releases/download/`: `pbp/play_by_play_YYYY.parquet` (local `pbp-YYYY.parquet`), `pfr_advstats/advstats_week_pass_YYYY.parquet` (local `pass-YYYY.parquet`), `injuries/injuries_YYYY.parquet` (local `inj-YYYY.parquet`), `snap_counts/snap_counts_YYYY.parquet` (local `snap-YYYY.parquet`), 2018–26; `ftn_charting/ftn_charting_YYYY.parquet` (local `ftn-YYYY.parquet`), 2022–26; `players/players.parquet`; and schedule.csv from nflverse/nfldata main data/games.csv. Defensive PFR files were also downloaded for source audit but not necessary for the pressure feature, which uses opponent offensive pressure counts instead.

From this directory with pandas, pyarrow, NumPy, scikit-learn and threadpoolctl:

```sh
python study.py --cache /path/to/source-cache --output results.json
python -m unittest -v test_study
```

Local cache reuses source SHA256-matched derived features only. Do not publish source assets or the ephemeral feature cache. Tests cover pooled sparse event rates, target-week cutoff, injury group boundaries.
The compact JSON tables store metric names in columns and one matching numeric row per variant; selected variants and exact-replay objects are explicitly named.
