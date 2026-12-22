# Tamrin Trading workflow

The first implementation is an ASX ordinary-share setup screen and a manual
trade journal. It does not place or manage broker orders.

## Workflow

1. Review candidates on **Trading**. The screen only uses fresh cached daily
   bars through the last completed ASX session; it does not fetch prices from a
   provider. Candidates remain visible when volume is not confirmed, and their
   entry-readiness state shows “Waiting for volume.” Logging an already-opened
   trade remains available so the journal can capture actual fills even when a
   setup did not meet the rule.
2. Add candidates to an existing personal watchlist using the watchlist menu.
   This is the setup/candidate list; it is separate from the structured trade
   journal.
3. After opening a trade elsewhere, record the actual fill, share quantity,
   entry ATR14, account equity, notes, and manual moving-average/chart review.
   The suggested position size is capped by both 2% planned risk and
   `min($2,000, 20% of account equity)`. The journal reports if the actual
   quantity exceeds either limit; it does not prevent recording the fill.
4. Review open trades for stop stage, close-below-stop status, stale price data,
   and the 15-session review reminder. Record exit date, price, and reason to
   close a journal entry.

The initial stop is entry price minus 2 × ATR14. A close at least 2 ATR above
entry moves the displayed stop to breakeven. At 3 ATR, the displayed stop trails
at the greater of entry price and the highest high since entry minus 3 × entry
ATR14. These are review values, not broker instructions.

## Automated checks and v1 assumptions

- SMA21 and SMA150 are calculated; the short/medium multiple-moving-average
  chart checks remain manual because their periods were not specified.
- Volume confirmation is provisional: either the latest volume and 5-session
  average both exceed the 50-session average, or up-day volume exceeds
  down-day volume over the last 10 sessions. The 10-session lookback is an
  implementation assumption and should be checked against the written plan.
- MACD/price alignment is a numerical proxy, not visual divergence analysis.
  Trendlines and chart-pattern judgment remain manual.
- The 15-session reminder is not an automatic exit; the plan's meaning of
  “inactive” is not yet machine-defined.
- Indicators and risk values are decision support only, not financial advice.

## Migration note

The Tamrin migration and multi-user migration both descend from
`20261216_0092`; this branch includes the `20261221_0093` migration and a merge
revision so databases already at 0093 can upgrade safely. The merge revision
only joins migration history; it does not repeat either schema change.
