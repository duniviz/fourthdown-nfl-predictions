# QB-adjusted team ratings and competitive-play efficiency (December 28, 2026)

Research-only Dimers-inspired independent experiment; no proprietary Dimers data, model, or weights. Uses free nflverse schedule and play-by-play sources (CC BY 4.0). The baseline is a separately fitted rich historical approximation, **not** a reconstruction of FourthDown's live forecasts. Exclude kneels/spikes, reconcile play-by-play scores to final schedule results, and freeze all feature construction before adding that week's results. Prior week's primary quarterback is a proxy, not independently verified pregame starter information.

- Baseline: team rating updated by capped scoring-margin residuals, recency form/efficiency, home/neutral venue, rest, division. Ratings revert 1/3 toward league mean each offseason.
- QB power: observe previous games' actual primary dropback QB only after the game; update a QB-neutral team rating after subtracting his prior-history, shrinkage-adjusted EPA contribution. Estimate next week's QB contribution using the most recent primary QB and prior-season carryover. Cap at seven points; no target-game identity enters features.
- Competitive play: offense/defense EPA, success rate, pass and rush EPA only when pre-play possession-team WP is 10–90%. Require 20 qualifying plays and five each pass/run for game-level features; require three prior games in last five. Preserve all-play baseline features alongside them.
- Both: concatenate both additions. Direct logistic winner and separate ridge margin/total models; fit only seasons before each evaluation season. Choose winner variant on 2022–23 Brier, then evaluate 2024–26 without further selection.

## Holdout results (paired, 621 games / 618 non-ties; 2024–26)

|Variant|Winner hits|Brier (lower better)|Margin MAE|Total MAE|ATS hits / 612|O/U hits / 618|
|---|---:|---:|---:|---:|---:|---:|
|Baseline|395/618|.216111|9.961|10.677|295|297|
|QB power (tune-selected)|402/618|.216053|9.949|10.710|304|303|
|Competitive|399/618|.215778|9.967|10.675|304|294|
|Both|403/618|.215630|9.949|10.728|308|301|

QB-adjusted rates gave seven more winners, but probability improvement was negligible, and total error worsened. The combined model had the best retrospective holdout Brier but did not win the earlier tuning split. All historical schedule lines are references, not verified DK quotes. Exact archived delta replay uses only matched official pregame records and finals, with verified timestamps/identities, and reports changes against actual frozen centers (not actual challenger publications).

## Official saved-lock delta replay

|Variant|Regular winners|Regular ATS|ML winners|ML ATS|Regular Brier (27)|ML Brier (27)|
|---|---:|---:|---:|---:|---:|---:|
|Baseline|45/67|34/67|28/50|23/50|.206018|.249015|
|QB power|45/67|32/67|29/50|23/50|.217448|.258722|
|Competitive|44/67|34/67|28/50|21/50|.201239|.243432|
|Both|43/67|32/67|28/50|24/50|.213587|.254032|

The probability replay adds the candidate-minus-baseline log-odds delta to the actual archived non-tie simulation proportion; the score replay adds the margin delta once. These reconstructed challengers are not frozen pregame predictions; the baseline margin sample is 68 regular/51 selected ML, 67/50 non-tie decisive comparisons. Competitive-play calibration reduced archived Brier for both models but was not tune-selected, did not consistently improve year-by-year Brier, and its ML ATS replay lost two. QB power improved ML margin MAE only 10.174→10.166; combined margin 10.174→10.160 and one ATS gain, but probability error worsened. No robust production promotion. Retain for research and prospectively validate probabilities separately from score picks.

Reproduce using Python pandas, pyarrow, numpy, sklearn and threadpoolctl. Use nflverse schedules CSV and 2018–26 PBP files named pbp-YYYY.parquet in cache. Input hashes and coverage in results.json.

```sh
python study.py --cache /path/to/source-cache --output results.json
python -m unittest -v test_study
```
