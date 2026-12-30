# Men's basketball direct market learner — Dec 30, 2026

The owner requested the weekly learner on the existing ML card for **winner and combined total recommendations**. This is a direct probability estimate, not a new predicted score or a recalibration of the 10,000 score simulations. Regular, spreads, numeric ML scores, simulation distributions and existing frozen grades stay unchanged.

Data: current archive `research/ncaa/live/college-basketball/2027.json` at commit `eec2df7f449ba834ae87aa0a7cfde26abcf7fd27`, SHA-256 `cf18001703d2429b16cae990dcc1760485f4d7e4a905106b31e72407c34e64cd`. Only independently verified pre-tip quotes, same event earlier quote, actual finals, and 8-hour result guard. Pushes excluded; no-picks are not hits. First 100 completed eligible examples train the conservative L2-regularized logistic regression (C=.10); same-day forecasts use only earlier completed records. Candidate features: Regular point margin/total, ML point margin/total, earlier quote, magnitude of model disagreement and distance to the current line; current spread magnitude for totals if known, and two-sided market log odds for winners. Other tested variants use Ridge point-error prediction, simple blends, recency weights, or separate feature subsets.

| Exact chronological replay | Regular | Score ML | Context logistic |
|---|---:|---:|---:|
| Winner (189) | 137 | 139 | 146 |
| Total (210) | 110 | 109 | 118 |

DraftKings favorite hit 143/189. Winner and total gains over score ML occurred in both chronological slices, but this is a limited reconstructed evaluation, not a fresh prospective record. For the selected Monday-noon Central refit cadence the replay is narrower: winner 82→85/102 (DK favorite 86/102); total 65→67/119. No spread variant consistently helped. Most of these archived predictions precede the Dec 27 scoring-context update (only 3 winner, 5 total evaluations used the new scoring recipe), so relative performance against that new recipe must be monitored rather than assumed. No odds were requested.

Production uses the exact context logistic feature recipe and a single frozen policy per completed week. The policy contains training sample counts and hashes, coefficients and scaling parameters; its weekly fingerprint accompanies each learner receipt. A learned pick requires matching verified current market and earlier pregame quote. Existing score-based leans remain available separately; the learner's result is captured only alongside a new exact matching official lock, and evaluated separately on finals. No historic locks are rewritten or retrospectively awarded hits. If an input or minimum sample is missing, the score-based forecast remains. Rollback: repository variable FOURTHDOWN_NCAAM_WEEKLY_MARKETS=off. No new odds refresh schedule.

Reproduce with the above archived source:
```sh
git show eec2df7f449ba834ae87aa0a7cfde26abcf7fd27:research/ncaa/live/college-basketball/2027.json >/tmp/mbb-locks.json
PYTHONPATH=. python research/college-adaptive-markets/replay.py --source /tmp/mbb-locks.json --output /tmp/mbb-market-results.json
python -m unittest discover -s tests -p test_ncaam_adaptive_markets.py
```

Separate historical exploration found a small gain in predicted combined-points error from an online opponent-adjusted efficiency/possession candidate (2024 13.238→13.122, 2025 13.062→12.939, 2026 13.802→13.704, current season 14.328→14.275). Its rebuilt current exact-line totals hit 185→187/327, but no-picks rose 2→6. The margin blend lost 4 ATS hits (165→161/326). The conference-strength model also lost 10 ATS hits (165→155/326), despite lowering margin error, and current conference coverage was partial. Both are separate research findings, not promoted. Football bowl sample: 7 eligible postseason games; best existing market choices 5/7 winners, 5/7 ATS, 7/7 totals; no tested Regular/ML blend improved those. Opt-outs remain unverified. No college football production changes.
