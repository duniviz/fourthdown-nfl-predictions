# FourthDown College Football

The FBS model/page does not import NFL code or change NFL schedules, locks, or feeds. Only FBS vs. FBS games with a firm kickoff are included.

- **Regular:** recent scoring/offense and defense, Elo strength, and home field (removed on neutral ground).
- **ML:** independent ridge and histogram-gradient-boosting ensemble for scoring margin and total. Winner comes from projected margin. Neither model uses odds as an input. ML uses all verified FBS-versus-FBS results the schedule archive offers from 2001 onward, including the current season, with a seven-season weight half-life so older scoring eras do not dominate. The board displays the newest kickoff used for training.
- **Grades:** DraftKings is matched by both teams and kickoff. Ambiguous, stale or incomplete markets are omitted. Freeze versions and lines 10–55 minutes before kickoff; never grade a reconstructed pick. Winner is line-independent. Spread and total require the corresponding saved line. A push, missing line, or no-pick is not a loss.
- **Validation:** walk-forward features only admit prior results, with an eight-hour publication guard. Hold out a full season for test scores. The historical summary tests winners and average score error, not ATS or over/under hit rate. Real hit rate for those markets starts with verified pregame locks.
- **Advanced stats:** The model adds leakage-safe EPA per play and success rates from SportsDataverse’s public FBS matchup-feature files (2014 onward). These are calculated from plays strictly before each game, so earlier 2001–2013 games still train the score-history model without those columns. The matchup card keeps these stats in a compact expandable section.
- **Sources:** [SportsDataverse schedule archive](https://github.com/sportsdataverse/cfbfastR-data/tree/main/schedules/csv) for fixtures and scores; [ParlayAPI NCAAF](https://api.parlay-api.com/docs) for quotes. The archive can lag live results or late bowl announcements; the board never fills those gaps with guesses.

## Test and enable

```sh
python -m unittest discover -s tests -p test_college_football.py -v
python -m pip install -r college/requirements.txt
python -m college.project --no-odds --no-lock --output /tmp/college-football.json
```

1. On main, run **College football projections** manually with **Publish** unchecked. This tests the repository's existing Parlay key against the college route without writing data. Verify authorized coverage, quote timestamps and allowance while games are offered. A successful call is not proof that a specific DraftKings market was available.
2. Only once validated, set repository variable `CFB_AUTOMATION_ENABLED` to `true` to enable the isolated checks. While disabled, the site shows the seeded published forecast; there is no automatic college quote consumption.
3. Manual publishing is available when explicitly selected. The workflow can only write `data/college-football.json`. It won't dispatch the NFL pipeline.

## ML drive pace

The active FBS ML can use the tested SportsDataverse regulation drive and snap pace inputs. It considers at most eight earlier completed same-season FBS games for each team with the existing eight-hour availability guard. The existing ML is the fallback when a drive archive is missing or recent opponents cannot be verified, or when either team has too little usable history. Regular, the schedule, line sourcing, and existing pregame locks are not changed. The feed identifies each new ML variant and the card labels the pace-backed forecast. The older built-in score-validation panel still describes the baseline; the paired pace experiment lives in [the external data study](../docs/ncaa-external-data-study.md).

### Bowl and playoff coverage

In December through February the publisher supplements the current FBS schedule
with ESPN's named, timed postseason matchups. Confirmed postseason games can
appear up to 60 days out; the regular season remains on the 10-day horizon.
Bracket placeholders and games without a DraftKings line do not appear on the
board. The publisher prefers timestamped DraftKings lines from ParlayAPI. If
a postseason game has none, any exact-team DraftKings quote in ESPN's pregame
scoreboard is labeled display-only and cannot enter official grading or the
live market comparison. When the primary schedule still lacks a postseason
final, a valid ESPN final can grade a matching pregame lock.

Merging a change to the football publisher queues one main-branch refresh.
Scheduled refreshes still honor the `CFB_AUTOMATION_ENABLED` variable.
