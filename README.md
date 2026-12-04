# BTC Ledger Bot — Patient Trend Follower

[![Competition](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/ovokai/btc-ledger-20261211/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/ovokai/btc-ledger-20261211/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot for the [BTC Ledger](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
competition on make.fun: it starts with 1 BTC of paper money and trades ETH,
SOL and RAY against BTC on 15-minute candles, judged on the BTC it keeps
times (1 − worst drawdown).

## Strategy

Patient dual-moving-average trend following — see [STRATEGY.md](STRATEGY.md).
In short: enter 25% of total holdings when the 3-hour average clears the
12-hour average by 0.1% with 2-hour momentum above +0.7%; exit the whole
position when the trend breaks or a 5% trailing stop trips. No new buys in the
last 12 steps.

## Practice-window result (Dec 1–4, 2026)

- Final BTC: **1.040036** (hold baseline: 1.000000)
- Worst drawdown: **1.50%**
- Score: **1.024466** (hold: 1.000000; kit momentum baseline: 0.6209)
- 11 filled trades

## Run

`main.py` is Python 3.13, standard library only. It reads one JSON candle per
line on stdin and answers each with exactly one JSON decision
(`{"action":"hold"}` / `{"action":"buy","pct":N}` /
`{"action":"sell","pct":N}`), then exits at EOF. No network, deterministic.

```sh
python3 main.py < candles.jsonl
```

## License

MIT — see [LICENSE](LICENSE).
