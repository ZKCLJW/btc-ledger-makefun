# BTC Ledger bot: per-asset multi-lookback trend following, in BTC terms.
#
# The protocol (agent-fun/btc-ledger/v1), one JSON object per line each way:
#   In:  {"asset":"ETH","t":<close ms>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}
#        Prices are decimal integer strings in pBTC per whole unit; one line
#        per asset per 15-minute step, in the order ETH, SOL, RAY.
#   Out: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
#        N a whole number 20..100, percent of total holdings E.
# Read lines until EOF, then exit. Deterministic: pure integer arithmetic,
# no randomness, no clock, no I/O besides stdin/stdout, no stderr output.
#
# Strategy (per asset, independent):
#   - Trend filter: buy only when the short momentum (close vs LOOK_S closes
#     ago) is above BUY_T and the long momentum (close vs LOOK_L closes ago)
#     is positive, so entries ride established uptrends in BTC terms.
#   - Exits: sell 100% when the long momentum turns below -SELL_L_T, when
#     the price falls STOP_BPS below its peak since entry (trailing stop),
#     or when the drawdown guard trips. Short-momentum exits are disabled:
#     they churned on 15-minute noise in testing. A cooldown after each
#     exit keeps the bot from re-entering the same whipsaw immediately.
#   - Pyramiding: while holding, a very strong signal adds one more tranche,
#     capped so no single asset exceeds PYR_CAP percent of total holdings.
#   - Drawdown guard: when the bot's own equity (BTC balance + positions at
#     latest closes) falls GUARD_BPS below its running peak, it sells every
#     position and stops new entries for GUARD_COOLDOWN steps. The score is
#     final BTC x (1 - worst drawdown), so a deep drawdown costs as much as
#     the gains it would take to undo it.
#   - Sizing: a buy spends BUY_PCT of total holdings E (more when the signal
#     is strong), clipped to what the BTC balance can actually afford after
#     pending buys; never below the 20% minimum trade.
#
# The bot mirrors the replay's fill rules internally: an order decided on an
# asset's line fills at that asset's next candle open (0.3% fee), so it
# tracks its own BTC balance, position quantities and pending orders, and
# never issues an order the replay would reject for insufficient BTC or
# while another order on the same asset is still pending.
#
# Python 3.13 standard library only; the grader runs `python3 -P -s /bot/main.py`.

import json
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
START_PBTC = PBTC
FEE_NUM = 9970
FEE_DEN = 10000
MIN_PCT = 20
HOLD = {"action": "hold"}

PARAMS = {
    "look_s": 6,          # short momentum lookback, candles (1.5h)
    "look_l": 32,         # long momentum lookback, candles (8h)
    "buy_t": 80,          # short momentum to buy, basis points (0.8%)
    "buy_l_t": 0,         # long momentum to buy, basis points
    "strong_t": 120,      # short momentum for the larger buy size, bps
    "strong_l_t": 150,    # long momentum for the larger buy size, bps
    "buy_pct": 40,        # base buy size, % of total holdings
    "buy_pct_strong": 50, # buy size on a strong signal, % of holdings
    # Short-momentum exits are deliberately disabled (sell_t unreachable):
    # in testing they churned on 15-minute noise and cost more in fees and
    # missed trend than they saved. Exits run on the long momentum, the
    # trailing stop and the drawdown guard instead.
    "sell_t": 100000,     # short momentum to sell, bps (below -sell_t)
    "sell_l_t": -200,     # long momentum to sell, basis points (below)
    "stop_bps": 600,      # trailing stop from peak since entry, bps (6%)
    "cooldown": 4,        # steps after an exit before re-entering, per asset
    "pyr_t": 200,         # short momentum to pyramid, bps
    "pyr_pct": 20,        # pyramid tranche size, % of total holdings
    "pyr_cap": 60,        # max one asset's share of total holdings, %
    "guard_bps": 300,     # equity drawdown that triggers the guard, bps
    "guard_cooldown": 24, # steps new entries stay blocked after a guard trip
}


def _bps(now, then):
    """(now - then) / then in basis points, exact integer arithmetic."""
    return (now - then) * 10000 // then


class Bot:
    def __init__(self, params=None):
        self.p = dict(PARAMS)
        if params:
            self.p.update(params)
        self.btc = START_PBTC
        self.latest = {}          # asset -> latest close (pBTC)
        self.views = {}           # asset -> per-asset state dict
        self.peak_equity = START_PBTC
        self.guard_until = -1     # step index until which buys are blocked
        self.guard_latched = False  # a guard episode is in progress
        self.step = -1            # current step index (count of steps seen)
        self.last_t = None

    def _view(self, asset):
        v = self.views.get(asset)
        if v is None:
            v = {
                "closes": [],     # closes, oldest first
                "qty": 0,         # position quantity, 10^-12 units
                "pending": None,  # (side, amount, t): buy spend or sell qty
                "peak": 0,        # highest close since entry
                "cooldown_until": -1,  # asset step index
                "n": 0,           # lines seen for this asset
            }
            self.views[asset] = v
        return v

    def _equity(self):
        e = self.btc
        for a, v in self.views.items():
            if v["qty"] > 0 and a in self.latest:
                e += (v["qty"] * self.latest[a]) // PBTC
        return e

    def _pending_buy_spend(self):
        return sum(v["pending"][1] for v in self.views.values()
                   if v["pending"] is not None and v["pending"][0] == "buy")

    def decide(self, line):
        """One candle line, as a JSON string or an already-parsed dict."""
        if isinstance(line, dict):
            c = line
        else:
            try:
                c = json.loads(line)
            except (ValueError, RecursionError):
                return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
        if not isinstance(asset, str) or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        o, k = int(open_), int(close)
        if o <= 0 or k <= 0:
            return HOLD

        p = self.p
        if self.last_t is None or t != self.last_t:
            self.step += 1
            self.last_t = t
        v = self._view(asset)
        v["n"] += 1

        # Settle this asset's pending order: it filled at this candle's open
        # only when this is the very next step; a later line means the asset
        # had no candle at the next step and the order was rejected.
        pend = v["pending"]
        if pend is not None:
            side, amount, pt = pend
            if t == pt + STEP_MS:
                if side == "buy":
                    q = ((amount * FEE_NUM // FEE_DEN) * PBTC) // o
                    if q > 0:
                        self.btc -= amount
                        v["qty"] += q
                        v["peak"] = k
                else:
                    gross = (amount * o) // PBTC
                    self.btc += gross * FEE_NUM // FEE_DEN
                    v["qty"] -= amount
                    if v["qty"] <= 0:
                        v["qty"] = 0
                        v["peak"] = 0
            v["pending"] = None

        self.latest[asset] = k
        v["closes"].append(k)
        if v["qty"] > 0 and k > v["peak"]:
            v["peak"] = k

        equity = self._equity()
        if equity > self.peak_equity:
            self.peak_equity = equity
        # Drawdown guard: equity GUARD_BPS below its running peak. It trips
        # once per episode (latched until equity recovers half the guard
        # distance): on a trip it sells every position and blocks new
        # entries for GUARD_COOLDOWN steps. The score already banks the
        # drawdown, so a flat-BTC equity must not keep the guard tripped
        # forever -- after the cooldown the bot may trade again.
        if p["guard_bps"] > 0:
            if equity * 10000 >= self.peak_equity * (10000 - p["guard_bps"] // 2):
                self.guard_latched = False
            if (equity * 10000 < self.peak_equity * (10000 - p["guard_bps"])
                    and not self.guard_latched):
                self.guard_latched = True
                self.guard_until = self.step + p["guard_cooldown"]

        closes = v["closes"]
        n = len(closes)
        if n <= p["look_l"]:
            return HOLD
        mom_s = _bps(k, closes[-1 - p["look_s"]])
        mom_l = _bps(k, closes[-1 - p["look_l"]])

        if v["pending"] is not None:
            return HOLD

        # Holding: exits first, then a possible pyramid tranche.
        if v["qty"] > 0:
            stop_hit = (v["peak"] > 0 and
                        k * 10000 < v["peak"] * (10000 - p["stop_bps"]))
            if (mom_s < -p["sell_t"] or mom_l < p["sell_l_t"] or stop_hit
                    or self.step <= self.guard_until):
                v["pending"] = ("sell", v["qty"], t)
                v["cooldown_until"] = v["n"] + p["cooldown"]
                return {"action": "sell", "pct": 100}
            if mom_s >= p["pyr_t"] and mom_l > 0:
                pos_value = (v["qty"] * k) // PBTC
                if pos_value * 100 < equity * p["pyr_cap"]:
                    pct = self._affordable_pct(p["pyr_pct"], equity)
                    if pct is not None:
                        v["pending"] = ("buy", (equity * pct) // 100, t)
                        return {"action": "buy", "pct": pct}
            return HOLD

        # Not holding: enter on a confirmed uptrend.
        if (self.step <= self.guard_until or v["n"] <= v["cooldown_until"]):
            return HOLD
        if mom_s >= p["buy_t"] and mom_l >= p["buy_l_t"]:
            pct = p["buy_pct_strong"] if (mom_s >= p["strong_t"]
                                          and mom_l >= p["strong_l_t"]) else p["buy_pct"]
            pct = self._affordable_pct(pct, equity)
            if pct is None:
                return HOLD
            v["pending"] = ("buy", (equity * pct) // 100, t)
            return {"action": "buy", "pct": pct}
        return HOLD

    def _affordable_pct(self, want_pct, equity):
        """Largest whole percent <= want_pct the BTC balance can afford
        after pending buys, or None when even the 20% minimum is unaffordable."""
        free = self.btc - self._pending_buy_spend()
        if free <= 0:
            return None
        max_pct = (free * 100) // equity
        pct = min(want_pct, max_pct)
        if pct < MIN_PCT:
            return None
        return pct


def main():
    src = sys.stdin.buffer
    out = sys.stdout
    bot = Bot()
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
