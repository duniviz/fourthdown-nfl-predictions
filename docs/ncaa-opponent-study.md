# NCAA opponent-adjusted accuracy study

Run the **NCAA opponent-adjusted accuracy study** workflow manually to get a JSON report. Alternatively:

```sh
python -m pip install -r college/requirements.txt
python -m tools.ncaa_opponent_study --output /tmp/ncaa-opponent-study.json
```

This is read-only research. It does not change either game's page, model selection, lines, or publishing schedule. No API keys are required for the backtest. The JSON records archive content hashes, training and test counts, market coverage, paired results, and points of average error.

## Comparison

- **Regular vs. Regular with adjusted ratings:** The challenger gives a modest, fixed weight to separate offensive and defensive ratings that credit scoring relative to the opponent. It shrinks teams toward the average between seasons. Basketball also adjusts points per 100 possessions for the opponent when both teams have usable prior box scores.
- **ML vs. ML with adjusted ratings:** Same model families, training dates and pre-existing features. The challenger adds those rating features, not the sportsbook lines. Each ML holdout is fit only on earlier seasons. Within a holdout, completed games can update team features only after the eight-hour timestamp guard. The historical basketball input has calendar dates, not verified tipoff times, so same-day results are not used for that day's targets.
- **Judge the picks first:** Count both models on the same decided games per market. No picks, pushes and unavailable lines are counted separately, not as losses. Average margin and total error are secondary.

## Lines and promotion

Winner grades do not need a sportsbook line. No archived DraftKings quotes are bundled with this study. To grade spreads and totals, supply `--lines` with a JSON array of curated, time-stamped snapshots identified by `sport` (`football` or `basketball`), `game_id`, `kickoff`, `bookmaker` (`draftkings`), `captured_at`, `observed_at`, and `home_spread` and/or `total`. Use home-oriented spreads and exact kickoff/game matching. The historical basketball date-only archive cannot by itself verify real kickoff timestamps; don't attach lines to those reconstructed times. A true tipoff schedule and identity join are required for an ATS/O/U basketball replay. Missing, stale, duplicate or post-kickoff evidence is not approximated.

Do not promote on a lower average score error alone. Compare hit rates market by market on several holdouts and confirm comparable pregame lines before replacing any spread or total pick.

## First replay

[Full paired report](../research/ncaa-opponent-study-2026-12-07.json):

| Winner picks | Paired games | Current hits | Adjusted hits |
|---|---:|---:|---:|
| FBS Regular (2023–2025) | 2,396 | 1,688 | 1,710 |
| FBS ML (2023–2025) | 2,398 | 1,699 | 1,710 |
| NCAAM Regular (seasons ending 2024–2026) | 16,860 | 12,054 | 12,151 |
| NCAAM ML (seasons ending 2024–2026) | 16,862 | 12,143 | 12,194 |

The 2026 basketball archive does not contain its NCAA tournament. Regular has the clearer lift, with basketball improving in all three windows and football in two of three. ML's improvements are smaller. All spread and total hit rates remain unmeasured here because there are no qualifying saved DraftKings lines in the experiment. Keep the variants as challengers rather than switching live picks on this evidence alone.
