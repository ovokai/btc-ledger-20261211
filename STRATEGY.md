# Strategy

## Summary

A patient dual-moving-average trend follower on ETH, SOL and RAY quoted in BTC.
It only rides trends confirmed on two horizons, sizes each position at 25% of
total holdings (at most 75% invested, always keeping a BTC reserve), and exits
as soon as the trend breaks or a trailing stop trips, so a reversal costs one
position, never the book.

## Why this shape

The score is final BTC times (1 − worst drawdown), so drawdown is punished as
hard as missing upside, and every trade pays 0.3%. Chasing every 15-minute
wiggle gets whipsawed and fee'd to death — the kit's momentum baseline scores
about 0.62 on the practice window for exactly that reason. A slow trend filter
with patient exits is the robust middle: it captures most of a real trend and
sits in BTC when there is none.

## Signals (per asset, closes only)

- **Trend up** — enter when all hold:
  - SMA(12 closes, 3h) clears SMA(48 closes, 12h) by at least 0.1%
    (a crossover that only just touches is chop, not a trend);
  - 8-candle (2h) momentum above +0.7%;
  - 4-candle (1h) momentum above −1% (no buying into a sharp fall).
- **Trend down** — exit the whole position when any holds:
  - SMA(12) below SMA(48), or 8-candle momentum below −2%;
  - trailing stop: close more than 5% below the highest close since entry.
- **Sizing** — each entry buys 25% of total holdings; no scale-ins, no leverage.
- **Endgame** — no new buys in the last 12 steps: a buy that late barely has
  time to pay its fee before the forced closing sale.

## Bookkeeping

The bot mirrors the replay's integer rules exactly (fills at the next candle's
open, 0.3% fee, total holdings = BTC balance + positions at latest close), so
it only sends a buy its tracked balance covers and never issues a second order
for an asset whose previous order has not settled. No randomness, no wall
clock, no network — two runs on the same candles give byte-identical decisions.

## Practice-window result (Dec 1–4, 2026, via the kit's own replay rules)

| | Final BTC | Worst drawdown | Score |
|---|---|---|---|
| This bot | 1.040036 | 1.50% | 1.024466 |
| Hold (never trades) | 1.000000 | 0.00% | 1.000000 |
| Kit momentum baseline | 0.7880 | 21.20% | 0.6209 |

11 filled trades. Stress checks on the same data time-reversed (a synthetic
downtrend) and with shuffled returns score 0.964 and 0.949 — the bot gives back
little when the trend is against it, instead of riding a falling market down.
