# NFL totals: team penalties and referee/crew tendencies (December 27, 2026)

Research only. No live forecasting, simulation, quotes, locks, archived picks, or grading changes.

## Question and source evidence

The updated nflverse officials data now identifies officials using stable IDs from NFL official game reports. [Source and data dictionary](https://nflreadr.nflverse.com/reference/load_officials.html). Among 2,363 completed 2018–26 regular-season schedule games, 2,357 had a unique referee and 2,356 had all seven field crew positions. This historical file does **not** contain pregame assignment timestamps. Using the target game's actual referee or complete crew is a retrospective sensitivity, not proof those identities were available before kickoff. The strict separate head-referee replay uses independent official pregame documents.

The [NFL Week 16 pregame capsules announcement](https://media.nfl.com/football-information/2026/weekly-preview---capsules-/week-16-nfl-preview---capsules-) and corresponding official NFL weekly capsule PDFs for Weeks 11–16 name referee, both teams and kickoff time. Document creation and modification time precede kickoff; we retrieved the official source retrospectively, not a site snapshot frozen before each game. Match exact team order, game date/time and schedule game ID; 88 of 90 pages matched (two Week 16 pages failed exact match). A clearly misspelled month name “Deceber” is normalized only with an exact schedule match; receipt preserves original date text. Each matched page's factual assignment, document dates and URL is in [capsule-receipts.json](capsule-receipts.json). For the exact lock overlay, require document modification before capture and kickoff and same game identity. Crosswalk published referee name to unique stable official ID from completed **earlier** referee assignments only. 58 lock games had a resolved pregame head with prior tendency history, 42 had valid ML counterpart; two missing prior name crosswalks excluded. Full crew membership is not in the capsules and remains retrospective-only. No target-game actual official ID is substituted for the pregame name. 

## Model and cutoff

All features constructed before each season/week and updated only after that completed week; no target-game scores, penalty calls, market lines or box scores enter predictors. NFLverse play-by-play positive-yard flags with a valid team, one row per distinct play ID, are a practical enforced-penalty proxy (not an exact official flag count; zero-yard, declined/offsetting, and multiple-on-one-play entries may not be fully represented). Track each prior team's committed and drawn flags, yards, offensive possession-stalling types (holding, false start, delay, etc.), and defensive drive-extending types (DPI, holding, roughing, illegal contact). No attribution to individual official calls.

Baseline joint scoring Ridge alpha 100: prior up to 12 weighted games, half-life 5, prior-season downweight 0.55, 4-game league shrinkage; points, play volume, EPA/play, yards/play, pass share, turnovers, rest, division, fixed dome indicator and league scoring context. A separate Ridge alpha 50 learns previous out-of-sample total residuals using four candidate groups:
- Team penalty expectations matched with opponent drawn/committed rates.
- Head official stable-ID prior game-level penalty residuals (actual previous flags minus prior expected team flags, shrunk to zero with 12 pseudo games, max 40 prior assignments, half-life 16; min 5 prior assignments).
- Team + head context.
- Team + head + average of six other field officials' prior game-level residuals. Each official shares an association with prior game-level residual, not an estimate of which individual made a call.

Use 2023–24 tuning only for fixed weights 0/25/50/100%; require lower total MAE with no loss of O/U hits or team-score MAE. Evaluate held-out seasons 2025/26 separately; refit only on completed preceding weeks. Total-only overlay splits scoring delta equally across both teams, preserving margin/winner/ATS before any display rounding. Historical schedule lines only grade; not model features or verified DK. Exact official lock validation requires DraftKings source, quote timestamp ≤ observed ≤ capture < kickoff, 2h maximum quote age, exact game/final identity/line and ML publication before capture with selected model/source lineage. These are retrospective candidate overlays on real frozen quotes and forecasts, not prospective frozen picks.

## Results

Tuning selected zero weight for team-only, ref-only and full crew. Combined team+head 50% narrowly met the fixed tuning gate (544 games; total MAE 10.2902→10.2901, hits 266→268/539, team-score MAE 7.5158→7.5153), but failed to repeat.

| Historical unseen season | Matched games | Total MAE baseline → candidate | Hits baseline → candidate | Team-score MAE |
|---|---:|---:|---:|---:|
| 2025 team+head | 272 | 10.6807 → 10.6712 | 128 → 125 | 7.5059 → 7.5073 |
| 2026 team+head | 230 | 11.2456 → 11.2477 | 101 → 101 | 7.6108 → 7.6145 |
| 2025 full crew, fixed half | 243 | 10.8401 → 10.8410 | 116 → 113 | 7.5529 → 7.5587 |
| 2026 full crew, fixed half | 172 | 11.2435 → 11.2709 | 79 → 77 | 7.5870 → 7.5949 |

Exact official line + corroborated pregame NFL head assignment, retrospective combined team+head overlay:

| Model | Sample | Total MAE original → candidate | Hits original → candidate |
|---|---:|---:|---:|
| Our Model | 58 | 11.9824 → 11.9999 | 23 → 24 |
| ML | 42 | 11.8349 → 11.8227 | 17 → 18 |

The small ML improvement is not supported by consistent untouched season evidence; no promotion. Historical actual crew sensitivities, fixed-half diagnostics, full tune grid and pushes/no-picks remain in numeric report.

## Reproduce

Python with pandas, pyarrow, numpy and scikit-learn; Poppler pdfinfo/pdftotext. Official inputs are from main `90073fcb59fca7887ff114ffc6eabc6d6defc01f`. The free historical data can be revised; compare source hashes. Pair only completed prior weeks. Download original official capsule PDFs, extract only game assignment facts and metadata (do not redistribute documents).

```bash
W=$(mktemp -d)
SRC=https://github.com/nflverse/nflverse-data/releases/download
curl -fsSL "$SRC/schedules/games.parquet" -o "$W/schedule.parquet"
curl -fsSL "$SRC/officials/officials.parquet" -o "$W/officials.parquet"
for y in $(seq 2018 2026); do
  curl -fsSL "$SRC/pbp/play_by_play_$y.parquet" -o "$W/pbp-$y.parquet"
done
for w in $(seq 11 16); do
  curl -fsSL "https://media.nfl.com/content/dam/communications/football-communications/2026/capsules/Week%20$w%20Capsules.pdf" -o "$W/week-$w.pdf"
done
OPENBLAS_NUM_THREADS=1 python research/nfl/referee-penalty-context/study.py --data-dir "$W" --repo . --output "$W/result.json" --receipts-output "$W/capsule-receipts.json"
```

Source SHA-256:
```
5a4226cb265e665bcf59d5ef8da085df7c948f33967cb8925ab019e29fc0c06c  officials.parquet
55efdce93cb1cd2bd01d12b032b2bf00b173f604dfc1f1924acc467fa767329c  schedule.parquet
f7094b6b7e823a7fbd77702200a96596ca8ae838764eb43237df2b4f2f3006dc  pbp-2018.parquet
c336c366cdbc64eed18ada671a8dbe916051ea975f87ca2c454827633ed5353d  pbp-2019.parquet
05542194fdf3eed4b99d52847bba784bea3bea77448efa3b3acd6b640b5ab554  pbp-2020.parquet
4fa691f7e5db3c4ddb61b244f221e993779380166ed6cd20da7673a5bf3cc176  pbp-2021.parquet
0016adff5a7aa07463042cabea026fd2e002d2fa013f54ee7a4650b90181e59f  pbp-2022.parquet
9e829a9dc15d240de5254e4c1dc965507a980bc30db59ec80293505c09c0005f  pbp-2023.parquet
21965d501d33380e2f20a0b3330be18317c0111eb22e0b58e06f58c8dbc628d9  pbp-2024.parquet
2630195f81ef6ddbcc163fd9167eff2ea7a6a0a2bfc38fefbaaa59e7f5897321  pbp-2025.parquet
7ce6a14cd612d2f351dbf9d6d72f87c3f7a8eccb4833feb4d03ece5d781747a6  pbp-2026.parquet
78b0807dc6a60cdfb85e06e2e060c16ab267171fa26859a96a4a9837325db60a  week-11.pdf
17762f14378153267e516e9c326dc053169c1c22380a859c534e983c22c0fd80  week-12.pdf
051c8aa9bc38847a6b827d449613e5641fa3decde2274eacaa5f2f9f912ad1ee  week-13.pdf
6bdbf26874e4c1c90a6f4683e0b72f3ebf698f212286a0c7de003066ac03b43c  week-14.pdf
b3dadf3029bcd6afd632bfeee92abc593027059bfa123dae56c6fdfe1b4e81d7  week-15.pdf
e9962940b2154b08b1fe24644c1135b3b3193e17bfd1f3c05e4ab4ffd015ecf0  week-16.pdf
dafe27293d4b4f8ffc54cacca4777be14826928e195b7086ff80bac34753a66f  repo/data/game-official-pregame-locks.json
f6e6a3a97f751622f116ce4bb01876bb3ac4e48668042c163bf50c8562355d01  repo/data/game-official-results.json
```

[Exact captured result](../../../lab/data/nfl-referee-penalty-totals-2026-12-27.json) · [Lab summary](../../../lab/nfl-referee-penalty-totals-2026-12-27.html). CLI paths are portable; original result and capsule receipts are preserved without model changes.
