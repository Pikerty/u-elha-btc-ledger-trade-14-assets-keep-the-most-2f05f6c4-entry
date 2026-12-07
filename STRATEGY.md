# Strategy

The bot trades ETH, SOL and RAY quoted in BTC over 288 fifteen-minute steps. It starts with 1 BTC,
pays 0.3% per filled trade, must trade at least 20% of total holdings per order, and is scored on
final BTC × (1 − worst drawdown). The final window is recorded after entries close, so the bot is
built to generalize across regimes rather than to fit the practice window.

## How it decides

All state is mirrored from the candle lines with exact integer arithmetic (pBTC amounts, 10^-12
units): pending orders are applied at the asset's next candle open when its line arrives, and an
order whose asset has no candle at the next step is dropped, matching the engine. Decisions are a
deterministic function of the candles seen so far. Momentum `mom(L)` is `close / close[L steps ago] − 1`
over the asset's own closes. The step index is derived from candle timestamps, so missing candles
do not shift the schedule.

1. **Early allocation (step 32).** The first 8 hours are observation only. At step 32 the bot buys
   each asset whose 32-step momentum exceeds +0.5%: 35% of total holdings, or 45% when momentum
   exceeds +1%. Orders fill at the next open; sequential fills cap total exposure near 90%.
2. **Second chance (step 128).** An asset not yet held whose 96-step momentum exceeds +1.5% gets a
   25% entry. This catches trends that only emerge on day two.
3. **Dip sleeve.** When the common factor — the mean 1-step log return across ETH, SOL and RAY —
   falls below −1.2% in a single candle, the bot buys 20% of each asset that is not in a 96-step
   downtrend (mom96 > −3%). Dip positions exit at +1.2% take-profit, −1.8% stop, or after 48 bars.
   The same signal adds 20% to a held trend position that is losing less than 2% and weighs under
   70%. A one-candle common drop is mostly a BTC-denominator spike; alts quoted in BTC tend to
   recover part of it over the next hours, which is what this sleeve harvests.
4. **Trend exits.** A trend position exits on a −7% hard stop, or when price falls 5.5% below its
   peak close after a gain of at least +3.5% (trailing stop). At +5% gain, if the position weighs
   at least 40% of holdings, the bot sells 20% of holdings once to lock in part of the gain while
   the rest rides.
5. **Drawdown guard.** Because the score multiplies final BTC by (1 − worst drawdown), equity
   drawdown is capped directly: if equity falls more than 4% below its peak, everything is sold
   and entries are blocked for 32 steps.
6. **End of window.** No entries from step 256; all positions are sold from step 282, so the final
   equity points are not exposed to a last-candle reversal (the closing sale at the end charges the
   same 0.3% fee either way).
7. **Qualification.** The rules require at least one filled trade. If none has filled by step 232,
   the bot buys 20% of the asset with the strongest 96-step momentum and holds it under a −2.5%
   stop and a 3% trailing stop after +1.5%.

After any exit, the asset cools down for 16 steps before it can be bought again.

## Why this shape

The strategy was developed against an exact reimplementation of the kit's ledger engine, first
validated to reproduce the kit baselines to the pBTC (hold: 1,000,000,000,000; momentum:
620,892,344,722 on the practice window), then used for backtests on two data sets:

- the kit's practice window (2026-12-01 to 2026-12-04, DEX pool recordings), and
- 400 days of public 15-minute BTC-pair candles (ETH/BTC, SOL/BTC, and RAY/BTC constructed from
  RAY/USDT ÷ BTC/USDT), cut into cold-start 72-hour windows of 288 steps — the same shape as the
  final, including the bot seeing no history before step 0.

Findings that shaped the design:

- 15-minute momentum and breakout entries measured as losing trades: a 96-step breakout entry
  variant won only ~17% of its trades with an average trade return of −0.85% after fees, and the
  kit's candle-momentum baseline churns 440 trades on the practice window for a score of 0.62.
  Buying strength at the 15-minute scale mostly buys local tops; fees (0.6% per round trip) punish
  churn. Hence: few trades, wide exits, no breakout chasing.
- Forward returns after one-candle common-factor drops are the most reliable short-horizon effect
  in both data sets (mean reversion of the BTC-denominator spike), hence the dip sleeve with a
  small size and a tight take-profit.
- Early momentum allocation (buy at step 32 what rose over the first 8 hours, then hold with wide
  stops) kept most of the rally tail of buy-and-hold while cutting its typical drawdown roughly
  in half; adding later "trend confirmation" entries on top of it consistently hurt, because they
  buy after the move.
- Parameters sit on flat regions: perturbing the entry threshold (0.3–0.7%), stops (6–8%),
  trailing width (5–6%) or the dip threshold (−1.0% to −1.4%) moves the median backtest score by
  less than half a percent, and split-half (first vs second 200 days) medians agree within 0.1%.

## Backtest evidence

Practice window, graded with the kit's `grade-local` (process driver, Python 3.13; Docker was not
available on the build machine, so the score is the process driver's, with the L1 regrade
reproduced byte for byte):

| entry | score (BTC) | final BTC | worst drawdown | trades |
| --- | ---: | ---: | ---: | ---: |
| this bot | 1.0351 | 1.0481 | 1.24% | 7 |
| hold baseline | 1.0000 | 1.0000 | 0% | 0 (below the bar) |
| momentum baseline | 0.6209 | 0.7880 | 21.20% | 440 |
| buy-and-hold ETH 100% (simulator) | 1.0689 | 1.0886 | 1.81% | 1 |

The practice window was a strong alt rally (ETH +9.4%, SOL +7.0%, RAY +9.6% against BTC, almost all
of it on day three), so buy-and-hold is hard to beat there; the bot captures about half the rally
with a shallower drawdown, and unlike buy-and-hold it does not depend on the rally happening.

400-day public-data backtest, 133 non-overlapping cold-start 72-hour windows (score in BTC):

| strategy | mean | median | 90th pct | max | windows > 1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| this bot | 0.9818 | 0.9891 | 1.0063 | 1.0689 | 13% |
| buy-and-hold, equal 33% × 3 | 0.9579 | 0.9618 | 1.0073 | 1.1202 | 14% |
| candle-momentum baseline | 0.6109 | 0.6090 | 0.6430 | — | 0% |

Alt/BTC ratios drifted down over most of that sample (ETH −12%, SOL −24% over 400 days), so a
median below 1 is the honest expectation for any long-only bot; the design goal is to lose little
in flat or falling windows (median 0.989, worst decile ≈ 0.97) while keeping a convex tail in
rally windows (in windows where some asset rose more than 5%, the bot finishes above 1 in ~42% of
cases, against ~26% for a dip-only variant). Every backtest window had at least 2 filled trades,
so the minimum-trade bar is met without relying on the qualification rule.

## Limits

- The bot sees no pre-window history, so the first 8 hours cannot be traded on anything but noise;
  it deliberately sits them out.
- Public CEX candles differ from the final's DEX pool recordings (15-minute return correlation
  ≈ 0.85–0.88 on the practice overlap; DEX volatility is ~20% higher). Thresholds are therefore
  kept coarse and volatility-agnostic rather than tuned to either source.
- Position bookkeeping can differ from the engine by the one-step cross-asset fill timing (orders
  fill at opens the bot has not all seen when it answers the first line of a step). Sizing uses a
  conservative affordability check so this never turns into a rejected-order cascade; the local
  grade recorded 0 rejected decisions out of 864.
