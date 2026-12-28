# NFL grouped metric and weight sweep — December 28, 2026

This independent research extends the QB-power/competitive-play study in `../qb-power-competitive-efficiency`. It does not use Dimers proprietary data. It uses the same free, score-reconciled nflverse 2018–26 PBP and schedule inputs (CC BY 4.0) and the same 1,877 eligible row sample. The baseline is a reconstructed rich historical model, not the original live model.

## Exhaustive finite candidate space

All 128 subsets of seven groups: raw team ratings, recent scoring/allowance, overall offense/defense efficiency, pace and red-zone usage, detailed passing/rushing efficiency, QB-adjusted power, competitive-play efficiency. Four pregame context inputs always retained (week, home/neutral, division, rest difference). Each subset tests three regularization strengths, a boosted model, and a 50/50 middle-strength linear/boosted blend. Each configuration produces separate winner probability, margin and total. **640 candidates per target**; mean weights are fitted from previous seasons rather than manually cherry-picked.

Select top three per objective on 2022–23 only (winner hits, Brier, ATS hits, O/U hits, margin MAE, total MAE). Then enumerate the 19 distinct finalists including fixed baseline, all 171 distinct pairs, and 25/75, 50/50, 75/25 blend weights: **513 new weighted combinations**, 532 including finalists. Select each objective independently on 2022–23 only. Evaluate only the tune-selected candidates on 2024–26 matched sample; never choose a winner based on the holdout or official archive. This finite search is exhaustive for the stated groups/settings, not all conceivable models.

## Selected finalists vs fixed baseline

|Target objective|2024–26 baseline|Best tune-selected blend on holdout|Actual frozen Regular|Actual frozen selected ML|
|---|---:|---:|---:|---:|
|Winner hits (618)|395|402|45→45/67|28→30/50|
|Brier|.216111|.216339|.206018→.227101 (27)|.249015→.265052 (27)|
|Spread hits (612)|295|305|34→34/67|23→25/50|
|Total hits (618)|297|298|25→24/68|19→20/51|
|Margin MAE|9.961|9.925|9.340→9.574|10.174→10.304|
|Total MAE|10.677|10.721|11.949→11.920|11.837→11.754|

The last row's total-MAE-selected 50/50 blend improved ML O/U 19→23/51, Regular remained 25/68; held-out O/U 297→299 overall, but 2026 85→80/187 and total MAE worsened in 2024 and 2025. The ATS-selected blend improved ML spread hit rate 23→25/50 but margin MAE worsened substantially and winner picks fell 28→25/50. Winner-oriented blend added 7 historical winners (each year positive) and 2 saved ML winners but worsened exact frozen probability Brier and spread picks. No candidate cleared the production promotion gate. Do not treat retrospective market-specific gains as proof of robust benefit or calibrated confidence.

Exact archive replay adds candidate-minus-baseline score delta to actual frozen model centers, and probability log-odds delta to the actual frozen non-tie simulation fraction when exact 10k evidence exists. These are reconstructed challengers, not observed prospective results. Historical schedule lines are reference lines, not independent DK receipts. Mismatched identities, malformed timestamps, unavailable lines, and pushes excluded as appropriate. The archive comparison is diagnostic only. No live values or old locks have been modified.

The priority challenger for prospective testing is the ML total-MAE blend `039-light|114-blend|0.50`: first model is rating + scoring + overall efficiency + QB power; second combines medium ridge and boosted predictions from scoring + detailed efficiency + QB power + competitive efficiency. The blend itself is 50/50. Keep the live incumbent until sufficient prospectively paired results.

Reproduce:

```sh
python sweep.py --cache /path/to/source-cache --output results.json
python blends.py --cache /path/to/source-cache --sweep results.json --output blends-results.json
python -m unittest -v test_sweep
```

Full numerical results, top-three tuning choices and per-year holdout results in both JSON files. Source hashes and game-level coverage in the parent experiment's results.json. No paid sources.
