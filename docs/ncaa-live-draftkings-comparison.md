# College DraftKings comparison and compact boards

The college boards show only upcoming games with matched DraftKings odds. The
past games are not deleted: the model data sources and training stay unchanged.
Historical pregame observations, locked predictions, and final scores are in
`research/ncaa/live/college-{football,basketball}/<season>.json`. The site fetches
only the projection feed and compact season tallies. Football's older official
locks and results migrate into the season archive during its next publish.

The trial does not change the Regular or ML published picks. For each game and
market, it records the first verified quote observed and projection completed
10–55 minutes before the game. It can fill missing markets on a later run
without resetting markets already captured. Odds are attached only from the
matching DraftKings event, with a selection/market timestamp no more than two
hours old as of observation. A reschedule or conflicting team orientation is
not graded as the original matchup. Delayed, absent or ambiguous data is not
backfilled with a later quote.

A separate earlier DraftKings observation can supply the fixed 50/50 challenger
with a spread-derived margin and/or total. It must be for the same sportsbook
event, at least 30 minutes earlier, and observed at least 85 minutes before the
game. Regular, ML and the challenger are graded at the same later reference
price. The outright-winner benchmark is the DraftKings moneyline favorite.
The shadow compare reports paired decisions, disagreement hits, and separates
pushes, no-picks and unavailable results. Grading spread and totals at the
exact same line used to build the challenger would not test whether it flips
a side, so the two observations cannot substitute for one another.

Basketball's workflow checks for relevant windows twice an hour and otherwise
keeps its roughly six-hour refresh; it checks the current schedule before
loading full model history or contacting the odds provider. Football uses its
existing 30-minute cadence and retains the existing `CFB_AUTOMATION_ENABLED`
gate. Scheduled invocations can start late; the capture window fails closed.
A real odds test requires the repository's existing ParlayAPI credential.
Board and workflow diagnostics show how many DraftKings events were returned and
which share did not yield a verified slate match; the counts do not equate an
unmatched event with a DraftKings omission.
