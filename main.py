# BTC Ledger bot: selective early trend allocation + common-factor dip buying + risk-capped exits.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle line per 15-minute step and asset on stdin
# ({"asset":"ETH","t":<close ms>,"open":"...","high":"...","low":"...","close":"...","volume":"0"},
# prices are integer strings in pBTC per whole unit), answered with exactly one JSON decision line
# ({"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}, N a whole number 20..100)
# before the next line is read. The bot starts with 1 BTC (10^12 pBTC); orders fill at the asset's
# next candle open with a 0.3% fee; score is final BTC times (1 - worst drawdown) over 288 steps.
#
# Strategy (see STRATEGY.md for the full note and the backtest evidence):
#   - At step 32, buy each asset whose 32-step momentum exceeds +0.5% (35% of holdings, 45% when
#     momentum exceeds +1%). The first 8 hours are observation only: breakout-chasing at 15-minute
#     scale measured as a losing entry in backtests, while an early momentum allocation held with
#     wide exits kept the rally tail.
#   - At step 128, assets not yet held whose 96-step momentum exceeds +1.5% get a 25% entry.
#   - Dip sleeve: when the common factor (mean 1-step log return across ETH/SOL/RAY) drops below
#     -1.2% in one candle, buy 20% of assets not in a 96-step downtrend (mom96 > -3%); exit at
#     +1.2% take-profit, -1.8% stop, or 48 bars. The same signal adds 20% to a held trend position
#     that is not already losing more than 2%.
#   - Trend exits: -7% hard stop; trailing stop 5.5% below the peak close once gain reaches +3.5%;
#     one profit trim (sell 20% of holdings) at +5% when the position weighs at least 40%.
#   - Portfolio guard: if equity drawdown from its peak exceeds 4%, flatten everything and block
#     entries for 32 steps (the score multiplies final BTC by 1 - worst drawdown, so capping the
#     drawdown is worth more than marginal upside).
#   - Everything is flattened from step 282; no entries from step 256. If no trade has filled by
#     step 232 (the rules require at least one filled trade), buy 20% of the strongest 96-step
#     momentum asset and hold it under a -2.5% stop / 3% trailing stop.
#
# Bookkeeping mirrors the ledger engine with exact integer arithmetic (pBTC, 10^-12 units):
# pending orders are applied at the asset's next candle open when its line arrives (an order whose
# asset has no candle at the next step is dropped, matching the engine's no_candle rejection), so
# position weights, entry prices and equity used for sizing track the engine to within the small
# cross-asset fill-timing difference of one step. All decisions are deterministic functions of the
# candle lines seen so far: no randomness, no wall clock, no network, standard library only.

import json
import math
import sys

PBTC = 10 ** 12
QTY_PER_UNIT = 10 ** 12
STEP_MS = 15 * 60_000

ENTRY_STEP = 32
ENTRY_MOM_THR = 0.005
SIZE_EACH = 35
SIZE_STRONG = 45
STRONG_MOM = 0.01
SECOND_STEP = 128
SECOND_MOM96 = 0.015
SECOND_SIZE = 25
STOP = 0.07
TRAIL = 0.055
TRAIL_ACT = 0.035
TRIM_GAIN = 0.05
DIP_THR = -0.012
DIP_TP = 0.012
DIP_STOP = 0.018
DIP_MAXBARS = 48
DIP_SIZE = 20
DIP_MOM96_MIN = -0.03
EQ_GUARD = 0.04
EQ_COOLDOWN = 32
FLATTEN_STEP = 282
LAST_ENTRY_STEP = 256
QUAL_STEP = 232
COOLDOWN = 16
QUAL_STOP = 0.025
QUAL_TRAIL_ACT = 0.015
QUAL_TRAIL_MULT = 0.97
TRIM_WEIGHT = 40
TRIM_SIZE = 20
ADDON_MIN_GAIN = -0.02
ADDON_MAX_WEIGHT = 70
ADDON_SIZE = 20
QUAL_SIZE = 20

HOLD = {"action": "hold"}


def value(qty, price):
    return (qty * price) // QTY_PER_UNIT


def after_fee(x):
    return (x * 9970) // 10000


class Bot:
    def __init__(self):
        self.btc = PBTC
        self.qty = {}
        self.latest = {}
        self.pending = {}  # asset -> (side, amount, decided_t)
        self.hist = {}  # asset -> list of (t, open, close)
        self.pos = {}  # asset -> {"entry": int, "peak": int, "bars": int}
        self.kind = {}  # asset -> "trend" | "dip" | "qual"
        self.cool_until = {}
        self.trades = 0
        self.eq_peak = PBTC
        self.eq_block_until = -1
        self.t0 = None
        self._rets = {}
        self.common = None
        self.entered = set()
        self.second_done = set()
        self.trimmed = set()

    def equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0 and a in self.latest:
                e += value(q, self.latest[a])
        return e

    def weight(self, a, e):
        q = self.qty.get(a, 0)
        return value(q, self.latest[a]) / e if q > 0 and e > 0 else 0.0

    def apply_pending(self, a, t, op):
        pend = self.pending.pop(a, None)
        if pend is None:
            return
        side, amount, dec_t = pend
        if t != dec_t + STEP_MS:
            return  # no candle at the next step: the engine rejects the order
        if side == "buy":
            q = (after_fee(amount) * QTY_PER_UNIT) // op
            if q == 0:
                return
            self.btc -= amount
            old = self.qty.get(a, 0)
            self.qty[a] = old + q
            self.trades += 1
            if a in self.pos and old > 0:
                pos = self.pos[a]
                pos["entry"] = (pos["entry"] * old + op * q) // (old + q)
            else:
                self.pos[a] = {"entry": op, "peak": op, "bars": 0}
        else:
            gross = value(amount, op)
            self.btc += after_fee(gross)
            self.qty[a] = self.qty.get(a, 0) - amount
            self.trades += 1
            if self.qty[a] <= 0:
                self.qty[a] = 0
                self.pos.pop(a, None)

    def closes(self, a):
        return [x[2] for x in self.hist[a]]

    def mom(self, a, look):
        c = self.closes(a)
        return c[-1] / c[-1 - look] - 1 if len(c) > look else None

    def buy(self, a, t, e, pct):
        pend = sum(v[1] for v in self.pending.values() if v[0] == "buy")
        if (e * pct) // 100 > self.btc - pend:
            if (e * 20) // 100 <= self.btc - pend:
                pct = 20
            else:
                return HOLD
        self.pending[a] = ("buy", (e * pct) // 100, t)
        return {"action": "buy", "pct": pct}

    def sell_all(self, a, t):
        self.pending[a] = ("sell", self.qty[a], t)
        return {"action": "sell", "pct": 100}

    def decide_candle(self, a, t, op, cl):
        if self.t0 is None:
            self.t0 = t
        step = (t - self.t0) // STEP_MS
        prev_close = self.hist[a][-1][2] if a in self.hist and self.hist[a] else None
        self.apply_pending(a, t, op)
        self.latest[a] = cl
        self.hist.setdefault(a, []).append((t, op, cl))
        e = self.equity()
        if e > self.eq_peak:
            self.eq_peak = e
        pos = self.pos.get(a)
        if self.qty.get(a, 0) > 0 and pos:
            pos["bars"] += 1
            if cl > pos["peak"]:
                pos["peak"] = cl
        if prev_close:
            self._rets[a] = math.log(cl / prev_close)
        if a == "RAY" and len(self._rets) == 3:
            self.common = sum(self._rets.values()) / 3
            self._rets = {}
        eq_dd = 1 - e / self.eq_peak if self.eq_peak else 0.0
        if eq_dd > EQ_GUARD and step > self.eq_block_until:
            self.eq_block_until = step + EQ_COOLDOWN
        guard_block = step <= self.eq_block_until and eq_dd > EQ_GUARD * 0.7
        held = self.qty.get(a, 0) > 0
        kind = self.kind.get(a)
        if held and pos:
            gain = cl / pos["entry"] - 1
            ex = False
            if step >= FLATTEN_STEP or guard_block:
                ex = True
            elif kind == "dip":
                if gain <= -DIP_STOP or gain >= DIP_TP or pos["bars"] >= DIP_MAXBARS:
                    ex = True
            elif kind == "qual":
                if gain <= -QUAL_STOP or (gain >= QUAL_TRAIL_ACT and cl < pos["peak"] * QUAL_TRAIL_MULT):
                    ex = True
            else:
                if gain <= -STOP:
                    ex = True
                elif gain >= TRAIL_ACT and cl < pos["peak"] * (1 - TRAIL):
                    ex = True
            if ex:
                self.cool_until[a] = step + COOLDOWN
                return self.sell_all(a, t)
            if kind == "trend" and a not in self.trimmed and gain >= TRIM_GAIN and self.weight(a, e) * 100 >= 40:
                self.trimmed.add(a)
                q = (e * 20) // 100 * QTY_PER_UNIT // cl
                self.pending[a] = ("sell", min(q, self.qty[a]), t)
                return {"action": "sell", "pct": 20}
            if (
                kind == "trend"
                and self.common is not None
                and self.common < DIP_THR
                and gain > -0.02
                and self.weight(a, e) * 100 < 70
            ):
                return self.buy(a, t, e, 20)
            return HOLD
        if guard_block or step >= LAST_ENTRY_STEP:
            return HOLD
        if step < self.cool_until.get(a, -1):
            return HOLD
        if step >= ENTRY_STEP and a not in self.entered:
            self.entered.add(a)
            m = self.mom(a, min(32, step))
            if m is not None and m > ENTRY_MOM_THR:
                self.kind[a] = "trend"
                return self.buy(a, t, e, SIZE_STRONG if m > STRONG_MOM else SIZE_EACH)
            return HOLD
        if step >= SECOND_STEP and a not in self.second_done:
            self.second_done.add(a)
            if (self.mom(a, 96) or -9) > SECOND_MOM96:
                self.kind[a] = "trend"
                return self.buy(a, t, e, SECOND_SIZE)
        if self.common is not None and self.common < DIP_THR:
            m96 = self.mom(a, 96)
            if m96 is None or m96 > DIP_MOM96_MIN:
                self.kind[a] = "dip"
                return self.buy(a, t, e, DIP_SIZE)
        if self.trades == 0 and step >= QUAL_STEP:
            best = max(self.hist, key=lambda x: (self.mom(x, 96) or -9))
            if a == best:
                self.kind[a] = "qual"
                return self.buy(a, t, e, 20)
        return HOLD


BOT = Bot()


def decide(line):
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return HOLD
    if not isinstance(c, dict):
        return HOLD
    asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
    if not isinstance(asset, str) or type(t) is not int:
        return HOLD
    if not (
        isinstance(open_, str)
        and open_.isascii()
        and open_.isdigit()
        and isinstance(close, str)
        and close.isascii()
        and close.isdigit()
    ):
        return HOLD
    if len(open_) > 20 or len(close) > 20:
        return HOLD
    op, cl = int(open_), int(close)
    if op <= 0 or cl <= 0:
        return HOLD
    return BOT.decide_candle(asset, t, op, cl)


def main():
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
