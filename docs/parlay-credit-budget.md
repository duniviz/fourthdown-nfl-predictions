# Shared ParlayAPI credit budget
- Provider's free plan is 1,000 monthly credits. Current three-market DK
  game board is 3 credits per sport; an NFL props board is 3. Pricing and
  free usage endpoint are documented at https://parlay-api.com/pricing and
  https://parlay-api.com/docs. No odds call is needed for the free usage
  check. No account fields or API keys are saved in the ledger.
- Hold paid-credit requests through December 31 Central; reopen only when
  the free usage endpoint verifies available credit. Daily NFL odds refresh
  also skips during the hold; pregame NFL can use the existing quota-guarded
  SportsGameOdds backup if needed.
- Each normal paid request reserves 3 credits atomically on the main
  branch ledger using a compare-and-swap blob SHA, before contacting the
  odds endpoint. No shared token, usage result, or reservation means no paid
  call. Timeout/error keeps the reservation; do not blindly retry. Actual
  remaining and charge are reconciled from provider response headers.
- The ordinary ceiling is 900, with a maximum of 990 for genuine pregame
  requests. At least ten credits remain unused, unless outside consumers of
  the same account spend independently. The ledger uses the provider's
  actual remaining allowance, not just local requests. Unexpected larger
  provider charges shut down paid refreshes for the period.
- A full upcoming board serves every game scheduled in its eligible
  kickoff window. One daily check per market family, one attempted
  pregame check per distinct kickoff group; overlapping windows share a
  reservation. A pregame refresh also satisfies the daily slot. Off-season
  sports without near-term scheduled events do not spend.
- Future available kickoff groups in the current schedule guide
  allocation: pregame coverage takes precedence over ordinary daily
  requests; basketball preserves credits for remaining NFL/FBS kickoff
  groups. Unused football allocation disappears automatically as the
  upcoming schedules empty. Uncertain schedule reads reserve headroom.
  This is a rolling estimate, not a guarantee of every future market on
  a free quota. Provider coverage, delayed Actions runs and finite
  credits can still leave a market unavailable.
- College football has a separate fresh-marker backup that invokes the
  existing scheduled guard, not an unconditional odds poll. Existing
  basketball backup also observes the shared reservation. Saved college
  quotes can be shown with their original observed dates as display-only;
  no stale or ESPN display quote qualifies as an official lock.
- Research, simulations, grading, model learning and free data refreshes
  remain independent. No paid diagnostic requests or automatic upgrade.
