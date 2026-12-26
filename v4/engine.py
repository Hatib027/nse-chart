"""Execution and portfolio simulation.

Positions are held in adjusted units (real shares / factor at entry), so a split during a trade changes nothing.
Order of events each session: scheduled exits at the open, new entries at the open, stops then targets intraday
(stop wins when both trade in one candle), mark to market at the close, signals for the next session.
"""
import math
import numpy as np
import pandas as pd
from v4 import config as C


def buy_charges(value, k):
    fee = value * (k["exchange"] + k["sebi"]) + k["brokerage"]
    return value * (k["stt"] + k["stamp_buy"]) + fee * (1 + k["gst"])


def sell_charges(value, k):
    fee = value * (k["exchange"] + k["sebi"]) + k["brokerage"]
    return value * k["stt"] + fee * (1 + k["gst"]) + k["dp_per_sell"]


def size(equity, cash, entry, stop, turn_cr, open_risk, sector_value, pf):
    """Whole real shares. Returns 0 rather than forcing a trade past any limit."""
    per = entry - stop
    if per <= 0 or entry <= 0: return 0
    budget = min(equity * pf["risk_pct"], pf["max_risk_rs"], equity * pf["max_open_risk_pct"] - open_risk)
    q = min(budget / per, equity * pf["max_position_pct"] / entry,
            (equity * pf["max_sector_pct"] - sector_value) / entry,
            cash / (entry * 1.003), turn_cr * 1e7 * pf["max_adtv_pct"] / entry)
    return max(0, math.floor(q + 1e-9))


def locked(bar, prev_close):
    """A day with one price only, away from the previous close: treated as a circuit lock with no liquidity."""
    if bar.high - bar.low > 1e-9 or not np.isfinite(prev_close): return 0
    return 1 if bar.close > prev_close * 1.015 else -1 if bar.close < prev_close * 0.985 else 0


def simulate(prep, sigs, p, start=None, end=None, portfolio=True, costs=None, flat_cost=None, pf=None):
    """portfolio=True: one ₹16,000 account with every limit. portfolio=False: every signal is taken on its own
    ₹80-risk position (the strategy's edge, without cash or concurrency limits).
    flat_cost replaces itemised charges and slippage with a round-trip fraction of the position."""
    k = dict(C.COSTS, **(costs or {}))
    pf = dict(C.PORTFOLIO, **(pf or {}))
    slip = 0.0 if flat_cost is not None else k["slippage"]
    data, cal = prep["data"], prep["cal"]
    days = cal[(cal >= (start or cal[0])) & (cal <= (end or cal[-1]))]
    cash = equity = pf["capital"]
    book, orders, trades, curve = [], [], [], []
    skipped = dict(gap=0, size=0, cash_or_limits=0, correlation=0, circuit=0, no_bar=0)

    def close(pos, price, day, why, slipped=True):
        nonlocal cash
        px = price * (1 - slip) if slipped else price
        value = pos["units"] * px
        fees = flat_cost * pos["cost_value"] if flat_cost is not None else sell_charges(value, k)
        buy_fee = 0.0 if flat_cost is not None else pos["buy_fee"]
        cash += value - fees
        pnl = value - pos["cost_value"] - fees - buy_fee
        gross = pos["units"] * (price - pos["ref"])
        trades.append(dict(symbol=pos["symbol"], sector=pos["sector"], regime=pos["regime"],
                           signal_date=pos["signal_date"], entry_date=pos["date"], exit_date=day,
                           entry=pos["ref"] / pos["factor"], fill=pos["entry"] / pos["factor"],
                           exit=px / pos["factor"], qty=pos["qty"], risk_rs=pos["risk"], pnl=pnl,
                           r=pnl / pos["risk"], gross_r=gross / pos["risk"], held=pos["held"], why=why))
        book.remove(pos)

    for day in days:
        i = cal.get_loc(day)
        for pos in list(book):
            d = data[pos["symbol"]]
            if day not in d.index:
                pos["missing"] += 1
                if pos["missing"] >= 5: close(pos, pos["last"] * 0.8, day, "stopped trading")
                continue
            bar = d.loc[day]
            pos["missing"] = 0; pos["held"] += 1
            prev, pos["prev"] = pos["last"], pos["last"]
            if bool(bar.jump):                                  # unexplained gap: take the open, flag it
                close(pos, bar.open, day, "unexplained price jump")
            elif pos["exit"] and locked(bar, prev) != -1:
                close(pos, bar.open, day, pos["exit"])

        for o in orders:                                        # yesterday's signals, at today's open
            s = o["symbol"]; d = data[s]
            if any(q["symbol"] == s for q in book): continue
            if day not in d.index: skipped["no_bar"] += 1; continue
            bar = d.loc[day]
            if bool(bar.jump) or locked(bar, o["close"]) == 1: skipped["circuit"] += 1; continue
            if bar.open > o["close"] + C.GAP["max_up_atr"] * o["atr"] or bar.open <= o["close"] - p["stop_atr"] * o["atr"]:
                skipped["gap"] += 1; continue
            f = o["factor"]
            fill = bar.open * (1 + slip)
            stop = fill - p["stop_atr"] * o["atr"]
            risk_ps = fill - stop
            if portfolio:
                if len(book) >= pf["max_positions"]: skipped["cash_or_limits"] += 1; continue
                if correlated(data, s, book, o["signal_date"], pf): skipped["correlation"] += 1; continue
                open_risk = sum(q["units"] * max(0.0, q["last"] - q["stop"]) for q in book)
                sec = sum(q["units"] * q["last"] for q in book if q["sector"] == o["sector"])
                qty = size(equity, cash, fill / f, stop / f, o["turn"], open_risk, sec, pf)
            else:
                qty = size(pf["capital"], pf["capital"], fill / f, stop / f, o["turn"], 0.0, 0.0, pf)
            if qty < 1: skipped["size"] += 1; continue
            units = qty / f
            value = units * fill
            fee = 0.0 if flat_cost is not None else buy_charges(value, k)
            cash -= value + fee
            book.append(dict(symbol=s, sector=o["sector"], regime=o["regime"], signal_date=o["signal_date"], date=day,
                             qty=qty, units=units, factor=f, entry=fill, ref=float(bar.open), stop=stop,
                             target=fill + p["reward_r"] * risk_ps, cost_value=value, buy_fee=fee,
                             risk=units * risk_ps, atr=o["atr"], held=1, last=fill, prev=o["close"], high=fill,
                             exit=None, missing=0, entry_i=i))
        orders = []

        for pos in list(book):
            d = data[pos["symbol"]]
            if day not in d.index: continue
            bar = d.loc[day]
            prev = pos["prev"]
            pos["last"] = float(bar.close)
            if locked(bar, prev) == -1:                          # cannot sell today
                continue
            entered = pos["date"] == day
            if bar.low <= pos["stop"]:
                close(pos, pos["stop"] if entered else min(bar.open, pos["stop"]), day, "stop"); continue
            if bar.high >= pos["target"]:
                close(pos, pos["target"] if entered else max(bar.open, pos["target"]), day, "target", slipped=False); continue
            if p["trail_atr"]:                                    # applies from the next session
                pos["high"] = max(pos["high"], float(bar.close))
                pos["stop"] = max(pos["stop"], pos["high"] - p["trail_atr"] * float(bar.atr))
            if p["exit_ema"] and bar.close < bar[f"ema{p['exit_ema']}"]: pos["exit"] = "trend exit"
            elif pos["held"] >= p["max_hold"]: pos["exit"] = "time"

        held = sum(q["units"] * q["last"] for q in book)
        equity = cash + held if portfolio else pf["capital"]
        curve.append((day, equity, held))
        orders = [dict(c, signal_date=day) for c in sigs.get(day, [])]

    open_rows = [dict(symbol=q["symbol"], entry_date=q["date"], qty=q["qty"],
                      unrealised_r=(q["units"] * q["last"] - q["cost_value"]) / q["risk"]) for q in book]
    frame = pd.DataFrame(curve, columns=["date", "equity", "invested"]).set_index("date")
    return dict(trades=trades, curve=frame, skipped=skipped, open=open_rows)


def correlated(data, symbol, book, asof, pf):
    if not book: return False
    n = pf["corr_window"]
    ret = lambda s: data[s].close.loc[:asof].iloc[-n - 1:].pct_change().dropna()
    a = ret(symbol)
    for q in book:
        j = pd.concat([a, ret(q["symbol"])], axis=1, join="inner")
        if len(j) >= n // 2 and j.iloc[:, 0].corr(j.iloc[:, 1]) > pf["max_correlation"]: return True
    return False
