#!/usr/bin/env python3
# BTC Ledger bot: patient dual-moving-average trend follower on ETH/SOL/RAY quoted in BTC.
#
# Idea: over a 3-day window the alt/BTC ratios either trend or chop. Chasing every
# 15-minute wiggle pays 0.3% a trade and gets whipsawed (the kit momentum baseline
# scores ~0.62 on the practice window for exactly that reason), while the score
# multiplies final BTC by (1 - worst drawdown), so drawdown is punished as hard as
# missing upside. This bot therefore only rides trends that are confirmed on two
# horizons, sizes each position at 25% of total holdings (at most 75% invested,
# always keeping a BTC reserve), and exits as soon as the trend breaks or a
# trailing stop trips, so a reversal costs one position, never the book.
#
# Signals per asset (closes only; opens/highs/lows are never used for decisions):
#   - trend up:   SMA(12 closes, 3h) > SMA(48 closes, 12h) AND 8-candle (2h)
#                 momentum above +0.7% AND 4-candle momentum above -1%
#   - trend down: SMA(12) < SMA(48) OR 8-candle momentum below -2%
#   - trailing stop: close more than 5% below the highest close since entry
# Enter with buy 25% of total holdings when not holding and trend is up; exit the
# whole position (sell 100%) when holding and trend is down or the stop trips.
# No new buys in the last 12 steps: a buy that late barely has time to pay its fee.
#
# Bookkeeping mirrors the replay exactly (integer pBTC math): fills happen at the
# next candle's open, buys cost 0.3%, sells return 0.3% less, total holdings E is
# the BTC balance plus every position at its latest close. A buy is only sent when
# the tracked balance covers it, so the replay never rejects one. Everything is
# deterministic: no randomness, no wall clock, no network, no floats in money
# (floats only for the signal ratios, computed from exact integer closes).
#
# Protocol (agent-fun/btc-ledger/v1): one JSON line in per candle, exactly one
# JSON decision out per line, then exit at EOF. A line that cannot be read is
# answered with a hold so the bot never breaks lockstep.

import json
import sys

STEP_MS = 15 * 60_000          # one candle every 15 minutes
PBTC = 10 ** 12                # pBTC per BTC; qty is counted in 10^-12 units
START_PBTC = 10 ** 12          # the bot starts with 1 BTC
FEE_NUM = 9970                 # 0.3% fee: keep 9970 of every 10000
FEE_DEN = 10000

FAST_N = 12                    # 3 hours of closes
SLOW_N = 48                    # 12 hours of closes
MOM_N = 8                      # 2 hours for the momentum filter
MOM_SHORT_N = 4                # 1 hour for the entry guard
ENTRY_MOM = 0.007              # need +0.7% over MOM_N closes to enter
ENTRY_MOM_SHORT = -0.01        # and no worse than -1% over the last hour
ENTRY_SMA_MARGIN = 0.001       # fast average must clear the slow one by 0.1%:
                               # a crossover that only just touches is chop, not
                               # a trend (costs ~nothing on the practice window,
                               # cuts losers in a falling market)
EXIT_MOM = -0.02               # exit when 2h momentum falls under -2%
STOP_DROP = 0.05               # trailing stop: 5% under the peak since entry
BUY_PCT = 25                   # each entry is 25% of total holdings
TOTAL_STEPS = 288              # the replay window, per the rules
LAST_NO_BUY = 12               # no new entries in the final 12 steps
ASSETS = ("ETH", "SOL", "RAY")

HOLD = {"action": "hold"}


def value_pbtc(qty, price):
    """BTC value of qty units at price pBTC/unit, floored, as the replay does."""
    return (qty * price) // PBTC


class Book:
    """The bot's own ledger: BTC balance, positions, latest closes, pending orders.

    Mirrors the replay's integer rules so total holdings E and fill outcomes are
    computed exactly the way the grader computes them.
    """

    def __init__(self):
        self.balance = START_PBTC
        self.qty = {a: 0 for a in ASSETS}
        self.close = {a: None for a in ASSETS}
        self.pending = {}      # asset -> (side, spend_or_qty, decided_t)
        self.step = 0          # steps seen (distinct close times)
        self.last_t = None

    def total_holdings(self):
        e = self.balance
        for a in ASSETS:
            if self.qty[a] and self.close[a] is not None:
                e += value_pbtc(self.qty[a], self.close[a])
        return e

    def settle_pending(self, asset, t, open_price):
        """A pending order for this asset fills at this candle's open, but only
        when this is the very next step; a later line means the asset had no
        candle at the next step and the order was rejected."""
        order = self.pending.pop(asset, None)
        if order is None:
            return
        side, amount, decided_t = order
        if t != decided_t + STEP_MS:
            return  # rejected (no_candle): nothing changes
        if side == "buy":
            qty = ((amount * FEE_NUM // FEE_DEN) * PBTC) // open_price
            if qty == 0:
                return  # rejected (zero_qty): takes no BTC
            self.balance -= amount
            self.qty[asset] += qty
        else:
            gross = value_pbtc(amount, open_price)
            self.balance += gross * FEE_NUM // FEE_DEN
            self.qty[asset] -= amount

    def open_buy(self, asset, pct, t):
        """Record a buy decision if the tracked balance covers its spend."""
        e = self.total_holdings()
        spend = e * pct // 100
        reserved = sum(o[1] for o in self.pending.values() if o[0] == "buy")
        if spend <= 0 or spend > self.balance - reserved:
            return False
        self.pending[asset] = ("buy", spend, t)
        return True

    def open_sell(self, asset, pct, t):
        """Record a sell decision for pct of total holdings (whole position when
        that covers it), if anything is left to sell."""
        if self.qty[asset] <= 0:
            return False
        e = self.total_holdings()
        want = e * pct // 100
        qty = want * PBTC // self.close[asset]
        if qty >= self.qty[asset]:
            qty = self.qty[asset]
        sold_waiting = sum(o[1] for a, o in self.pending.items()
                           if a == asset and o[0] == "sell")
        if qty + sold_waiting > self.qty[asset]:
            qty = self.qty[asset] - sold_waiting
        if qty <= 0:
            return False
        self.pending[asset] = ("sell", qty, t)
        return True


class AssetState:
    """Per-asset signal state: close history, position peak, entry step."""

    def __init__(self):
        self.hist = []
        self.peak = 0

    def observe(self, close):
        self.hist.append(close)

    def ready(self):
        return len(self.hist) >= SLOW_N + 1

    def signals(self):
        h = self.hist
        fast = sum(h[-FAST_N:]) / FAST_N
        slow = sum(h[-SLOW_N:]) / SLOW_N
        mom = h[-1] / h[-MOM_N - 1] - 1.0
        mom_short = h[-1] / h[-MOM_SHORT_N] - 1.0
        return fast, slow, mom, mom_short


def decide(book, states, asset, t, open_price, close):
    """One decision for one candle line. Returns a dict to print as JSON."""
    if book.last_t is not None and t != book.last_t:
        book.step += 1
    book.last_t = t
    book.settle_pending(asset, t, open_price)
    book.close[asset] = close

    st = states[asset]
    st.observe(close)
    if not st.ready():
        return HOLD
    # Never stack a second order on an asset whose previous order has not
    # settled yet (a missing candle can delay the settle by a step).
    if asset in book.pending:
        return HOLD
    fast, slow, mom, mom_short = st.signals()
    holding = book.qty[asset] > 0

    if holding:
        st.peak = max(st.peak, close)
        trend_broken = fast < slow or mom < EXIT_MOM
        stopped_out = close < st.peak * (1 - STOP_DROP)
        if trend_broken or stopped_out:
            if book.open_sell(asset, 100, t):
                st.peak = 0
                return {"action": "sell", "pct": 100}
        return HOLD

    if book.step >= TOTAL_STEPS - LAST_NO_BUY:
        return HOLD
    trend_up = (fast > slow * (1 + ENTRY_SMA_MARGIN) and mom > ENTRY_MOM
                and mom_short > ENTRY_MOM_SHORT)
    if trend_up and book.open_buy(asset, BUY_PCT, t):
        st.peak = close
        return {"action": "buy", "pct": BUY_PCT}
    return HOLD


def parse_line(line):
    """Read one candle line; returns (asset, t, open, close) or None."""
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(c, dict):
        return None
    asset, t = c.get("asset"), c.get("t")
    open_, close = c.get("open"), c.get("close")
    if asset not in ASSETS or type(t) is not int:
        return None
    for p in (open_, close):
        if (not isinstance(p, str) or not p.isascii() or not p.isdigit()
                or len(p) > 20):
            return None
    open_i, close_i = int(open_), int(close)
    if open_i <= 0 or close_i <= 0:
        return None  # a zero price would divide by zero later; never sent, but hold
    return asset, t, open_i, close_i


def main():
    book = Book()
    states = {a: AssetState() for a in ASSETS}
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        parsed = parse_line(line)
        if parsed is None:
            out.write(json.dumps(HOLD, separators=(",", ":")) + "\n")
        else:
            asset, t, open_price, close = parsed
            out.write(json.dumps(decide(book, states, asset, t, open_price, close),
                                 separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
