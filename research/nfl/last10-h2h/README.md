# Regular NFL last-ten form + head-to-head study

## Fixed candidate

No changes to the live scoring model, simulations, recommendations, training selector, or old locks. This is a **prospective parallel test** of a fixed feature overlay for game totals and outright winner only (no spread candidate).

- Source: public nflverse schedule, regular-season rows since 2010. Compute team histories before ingesting any scores from the entire target week. The current week contributes only schedule metadata. Fit separate home/away score predictions with standardized Ridge alpha=100 on earlier completed weeks.
- Base: last32 points for/against, margin and outright winning fraction, season age weight 0.65, four pseudo-games at 22 points/side and 50% wins; rest, venue, division, week and league total. Dome flag only (no actual game weather). Last10 uses season weight 0.7 and three pseudo-games using last32 state. H2H up to six meetings within previous three seasons (season weight 0.5, five pseudo-games toward zero), prior expected score residuals and winning fraction; avoid raw historical outcome overconfidence.
- Candidate = exact frozen Regular estimate + 0.5×(combined feature model minus base feature model), bounded ±4 points separately for total and margin. Winner is the sign of the challenger margin. The DK total line is a grading anchor, never a training feature. Winner is straight-up, not a moneyline value claim.
- New records only during actual T−30..T−5 minutes, after the existing official pregame lock and before kickoff. Strict DK source and original timestamps, exact game and line, source commit, schedule input SHA-256, earlier-week training and feature hashes. If schedule history is missing/unfinalized, skip instead of dropping it. Receipts remain immutable, except appending a single verified exact settlement. No extra odds requests.

## Retrospective results (not prospective locks)

Earlier-week reconstructed schedule holdouts 2024–26 (780 games, 777 nonpush totals). Totals baseline 390/777, last10 406, H2H 392, combined 402; ATS baseline 353/767 vs combined 373/767 (not a live candidate); wins baseline 489/777 vs combined 496/777. Combined total MAE by year 10.049→9.902, 10.664→10.493, 11.062→11.058. Historical schedule lines aren't necessarily exact DK pregame captures.

Pinned main commit `6ca37f4befc529ef1d49c79963cf1a3562669d6a` (official-lock file 117 records; final archive 117 rows): paired eligible official Regular locks 76 after matching both markets and final identity and timestamps; prior-only residual replay, not a new pregame forecast record:

| Scope | Regular | Fixed candidate |
|---|---:|---:|
| W11–17 total hits | 27/76 | 31/76 |
| W11–17 total MAE | 11.728 | 11.761 |
| W11–17 winner hits | 51/75 | 54/75 |
| W13–16 total hits | 22/56 | 26/56 |
| W13–16 total MAE | 11.170 | 11.147 |
| W13–14 total hits | 13/28 | 15/28 |
| W15–17 holdout total hits | 9/29 | 11/29 |
| W15–17 total MAE | 10.261 | 10.253 |

ML overlay evidence was mixed; no ML challenger or production promotion. One game (BAL–CIN) remained a missed total. Samples are small, performance does not equal profitability, and the prior archive contains different historical production model versions. This research is not proof of gain for the latest live baseline.

College basketball same concept tested across 17,013 2024–26 holdouts: combined totals MAE 13.426→13.325,13.250→13.155,14.074→13.943, mostly last-ten form. No exact lines in historical compact source. No college production change.

[Open prospective Lab tracker](https://duniviz.github.io/fourthdown-nfl-predictions/lab/nfl-last10-h2h.html).
