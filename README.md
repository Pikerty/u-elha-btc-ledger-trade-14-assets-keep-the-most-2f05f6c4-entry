# u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-entry

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/Pikerty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-entry/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/Pikerty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-entry/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot for make.fun's BTC Ledger bounty: it starts with 1 BTC of paper money, trades ETH, SOL
and RAY against BTC on 15-minute candles over 288 steps, pays a 0.3% fee per trade, and is scored on
the BTC it keeps times (1 − worst drawdown). The bot observes the first 8 hours, allocates to assets
with positive 32-step momentum, buys one-candle common-factor dips, and exits on wide stops with a
portfolio drawdown guard. See [STRATEGY.md](STRATEGY.md) for how it decides and the backtest
evidence behind it. On the kit's practice window it scores 1.0351 BTC (final 1.0481 BTC, worst
drawdown 1.24%, 7 trades), against 0.6209 for the kit's momentum baseline.

## Run it

The bot speaks the `agent-fun/btc-ledger/v1` protocol: one JSON candle line per asset and step on
stdin, one JSON decision line per candle on stdout, in lockstep. It needs only Python 3.13's
standard library.

```sh
python3 main.py < candles.ndjson
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
