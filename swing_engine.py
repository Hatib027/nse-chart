"""Swing strategy: signals and event-driven backtest.  python swing_engine.py signals|backtest [--years 5]"""
import argparse, json, re
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
import pandas as pd
import nse_scanner as ns

# fixed in advance from the spec; do not tune these on test results
RISK, MAX_POS, SECTOR_CAP, OPEN_RISK, POS_CAP = .005, 5, .30, .025, .20
SLIP, BUY_FEE, SELL_FEE, DP = .0015, .00119, .00104, 15.34
MIN_SCORE, MAX_HOLD, UNIVERSE = 70, 15, 500
ETF = re.compile(r"(BEES|ETF)$|^(LIQUID|GOLDCASE|SILVERCASE)")
MULT = {"Strong bullish": 1, "Bullish": 1, "Sideways": .5, "Bearish": 0, "Risk-off": 0}
PTS = {"Strong bullish": 15, "Bullish": 11, "Sideways": 6, "Bearish": 0, "Risk-off": 0}


def wilder(s, n=14):
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def indicators(g):
    """Past-only indicators on split/bonus adjusted prices."""
    g = g.sort_values("date").set_index("date")
    level = (g.close / g.prev_close.replace(0, np.nan)).fillna(1.0).cumprod()
    f = level / g.close            # scale anchored at the first bar, so later data cannot change earlier values
    f = f / f.iloc[0]
    o, h, l, c = g.open * f, g.high * f, g.low * f, g.close * f
    d = pd.DataFrame(dict(open=o, high=h, low=l, close=c, factor=f))
    pc = c.shift()
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    d["atr"] = wilder(tr)
    up, dn = h.diff(), -l.diff()
    pdi = wilder(up.where((up > dn) & (up > 0), 0.0)) / d.atr
    mdi = wilder(dn.where((dn > up) & (dn > 0), 0.0)) / d.atr
    d["adx"] = wilder(100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan))
    gain, loss = wilder(c.diff().clip(lower=0)), wilder((-c.diff()).clip(lower=0))
    d["rsi"] = 100 * gain / (gain + loss).replace(0, np.nan)
    for n in (20, 50, 200):
        d[f"e{n}"] = c.ewm(span=n, adjust=False, min_periods=n).mean()
    d["volx"] = g.qty / g.qty.shift().rolling(20).mean()
    d["hi20"], d["prevhigh"] = h.shift().rolling(20).max(), h.shift()
    d["base10"] = (h.shift().rolling(10).max() - l.shift().rolling(10).min()) / pc
    d["hi252"] = h.rolling(252, min_periods=200).max()
    d["low5"], d["rsimin5"] = l.rolling(5).min(), d.rsi.rolling(5).min()
    d["turn20"], d["turn60"] = g.turnover_cr.rolling(20).mean(), g.turnover_cr.rolling(60).mean()
    d["ret63"], d["hv20"] = c / c.shift(63) - 1, c.pct_change().rolling(20).std() * np.sqrt(252)
    return d


def prepare(hist):
    data = {s: indicators(g) for s, g in hist.groupby("symbol") if len(g) >= 200}
    n = data.pop("NIFTYBEES")          # Nifty 50 proxy
    data = {s: d for s, d in data.items() if not ETF.search(s)}
    # point-in-time universe: the 500 most traded on each date, including stocks later delisted
    rank = pd.DataFrame({s: d.turn60 for s, d in data.items()}).rank(axis=1, ascending=False)
    member = rank <= UNIVERSE
    rs = pd.DataFrame({s: d.ret63 for s, d in data.items()}).reindex(n.index).sub(n.ret63, axis=0)
    rspct = rs.where(member.reindex(n.index, fill_value=False)).rank(axis=1, pct=True)
    above = pd.DataFrame({s: (d.close > d.e50).where(d.e50.notna()) for s, d in data.items()})
    breadth = above.astype(float).where(member).mean(axis=1) * 100
    atrp = n.atr / n.close
    wild = atrp > 1.5 * atrp.rolling(252, min_periods=100).median()
    regime = {}
    for day, x in n.iterrows():
        b = breadth.get(day, np.nan)
        if pd.isna(x.e200) or pd.isna(b): r = None
        elif wild[day]: r = "Risk-off"
        elif x.close < x.e200 or b < 30: r = "Bearish"
        elif x.close > x.e20 > x.e50 > x.e200 and b >= 60 and x.adx >= 20: r = "Strong bullish"
        elif x.close > x.e50 > x.e200 and b >= 45: r = "Bullish"
        else: r = "Sideways"
        regime[day] = r
    return data, n, member, rs, rspct, regime


def setups(x, rs):
    """Mandatory filters first; returns the strategies that fire on this closed candle."""
    if not (x.close > x.e50 > x.e200 and x.e20 > x.e50 and x.adx > 20 and x.turn20 >= 10 and rs > 0 and x.atr > 0):
        return []
    out = []
    if x.low5 <= x.e20 * 1.01 and x.rsimin5 > 45 and 50 <= x.rsi <= 68 and x.close > x.open and x.close > x.prevhigh and x.volx > 1:
        out.append("pullback")
    if x.close > x.hi20 and x.volx >= 1.5 and x.base10 <= .10:
        out.append("breakout")
    return out


def score(x, regime, rspct):
    clip = lambda v: float(min(1, max(0, v))) if np.isfinite(v) else 0.0
    loc = (x.close - x.low) / (x.high - x.low) if x.high > x.low else .5
    room = 1 if x.close >= x.hi252 * .99 else (x.hi252 - x.close) / (3 * x.atr)
    p = dict(regime=PTS[regime], trend=10 * clip((x.adx - 20) / 20) + 10 * clip((x.e50 / x.e200 - 1) / .10),
             relative_strength=20 * clip(rspct), volume=15 * clip(x.volx / 2),
             entry=10 * clip(loc) + 10 * clip(1 - (x.close - x.e20) / (3 * x.atr)), risk_reward=10 * clip(room))
    p = {k: round(v, 1) for k, v in p.items()}
    return round(sum(p.values()), 1), p


def signals_on(day, data, member, rs, rspct, regime, allowed):
    reg = regime.get(day)
    if not reg or MULT[reg] == 0 or day not in member.index:
        return []
    out = []
    for s in member.columns[member.loc[day].values]:
        d = data[s]
        if day not in d.index: continue
        x = d.loc[day]
        kinds = [k for k in setups(x, rs.at[day, s]) if k in allowed]
        if not kinds: continue
        total, parts = score(x, reg, rspct.at[day, s])
        out.append(dict(symbol=s, setup=kinds[0], score=total, parts=parts, x=x))
    return sorted(out, key=lambda r: -r["score"])


def target_exit_quantity(qty):
    """Sell half at 2R; if only one share exists, close the whole position."""
    qty = int(qty)
    if qty <= 0:
        return 0
    return qty if qty == 1 else qty // 2


def size(equity, cash, entry, stop, mult, open_risk, sector_used, turnover_cr):
    per = entry - stop
    if per <= 0 or mult <= 0: return 0
    return max(0, int(min(equity * RISK * mult / per, (equity * OPEN_RISK - open_risk) / per,
                          equity * POS_CAP / entry, (equity * SECTOR_CAP - sector_used) / entry,
                          cash / (entry * (1 + BUY_FEE)), turnover_cr * 1e7 * .01 / entry)))


def backtest(prep, sectors, allowed, capital=1_000_000.0):
    data, n, member, rs, rspct, regime = prep
    days = [d for d in n.index if regime.get(d)]
    cash, peak, pos, orders, trades, curve = capital, capital, {}, [], [], []
    equity = capital

    def sell(s, qty, price, day, why):
        nonlocal cash
        p = pos[s]; px = price * (1 - SLIP); got = qty * px * (1 - SELL_FEE) - DP
        cash += got; p["got"] += got; p["qty"] -= qty
        if p["qty"] == 0:
            trades.append(dict(symbol=s, setup=p["setup"], regime=p["regime"], entry_date=str(p["date"].date()),
                               exit_date=str(day.date()), pnl=p["got"] - p["paid"], r=(p["got"] - p["paid"]) / p["risk0"],
                               held=p["held"], why=why))
            del pos[s]

    for day in days:
        for s in list(pos):
            p, d = pos[s], data[s]
            if day not in d.index:
                p["missing"] += 1
                if p["missing"] >= 5: sell(s, p["qty"], p["last"] * .8, day, "stopped trading")
                continue
            x = d.loc[day]; p["held"] += 1; p["missing"] = 0
            if p["exit"]: sell(s, p["qty"], x.open, day, p["exit"])
        for o in orders:                                     # yesterday's signals
            s, sig = o["symbol"], o["x"]
            d = data[s]
            if s in pos or len(pos) >= MAX_POS or day not in d.index: continue
            x = d.loc[day]
            if o["setup"] == "pullback":
                if x.high < sig.high: continue
                entry = max(x.open, sig.high)
            else:
                entry = x.open
            if entry > sig.close + sig.atr * 1.5: continue    # gapped too far to chase
            entry *= 1 + SLIP
            stop = entry - 1.5 * sig.atr
            sec = sectors.get(s)
            used = sum(q["qty"] * q["last"] for t, q in pos.items() if sec and sectors.get(t) == sec)
            risk_now = sum(q["qty"] * max(0, q["last"] - q["stop"]) for q in pos.values())
            mult = MULT[o["regime"]] * (.5 if equity < peak * .9 else 1)
            qty = size(equity, cash, entry, stop, mult, risk_now, used, sig.turn20)
            if qty < 1: continue
            paid = qty * entry * (1 + BUY_FEE); cash -= paid
            pos[s] = dict(qty=qty, stop=stop, entry=entry, atr=sig.atr, date=day, setup=o["setup"], regime=o["regime"],
                          paid=paid, got=0.0, risk0=qty * (entry - stop), held=1, half=False, high=entry, last=entry, exit=None, missing=0)
        for s in list(pos):                                  # stop is checked before target (conservative)
            p, d = pos[s], data[s]
            if day not in d.index: continue
            x = d.loc[day]; p["last"] = x.close
            if x.low <= p["stop"]:
                sell(s, p["qty"], min(x.open, p["stop"]) if p["date"] != day else p["stop"], day, "stop"); continue
            target = p["entry"] + 3 * p["atr"]               # 2R
            if not p["half"] and x.high >= target:
                exit_qty = target_exit_quantity(p["qty"])
                fill = max(target, x.open) if p["date"] != day else target
                if exit_qty:
                    # A one-share position cannot be partially reduced: take the full 2R exit.
                    sell(s, exit_qty, fill, day, "2R (full position)" if exit_qty == p["qty"] else "2R")
                    if s not in pos:
                        continue
                p["half"] = True
            p["high"] = max(p["high"], x.close)
            if p["half"]: p["stop"] = max(p["stop"], p["entry"], p["high"] - 2 * x.atr)
            if x.close < x.e50: p["exit"] = "trend broke"
            elif p["held"] >= MAX_HOLD: p["exit"] = "time"
        equity = cash + sum(p["qty"] * p["last"] for p in pos.values())
        peak = max(peak, equity)
        curve.append((day, equity, 1 - cash / equity, regime[day]))
        orders = [dict(o, regime=regime[day]) for o in signals_on(day, data, member, rs, rspct, regime, allowed)
                  if o["score"] >= MIN_SCORE]
    return trades, pd.DataFrame(curve, columns=["date", "equity", "exposure", "regime"]).set_index("date")


def metrics(trades, curve, bench):
    if len(curve) < 2: return None
    eq, r = curve.equity, curve.equity.pct_change().dropna()
    pnl = [t["pnl"] for t in trades]
    win, loss = [p for p in pnl if p > 0], [p for p in pnl if p <= 0]
    streak = worst = 0
    for p in pnl:
        streak = streak + 1 if p <= 0 else 0; worst = max(worst, streak)
    years = max((eq.index[-1] - eq.index[0]).days / 365.25, 1 / 365.25)
    down = np.sqrt((r.clip(upper=0) ** 2).mean())
    avg = lambda a: round(float(np.mean(a)), 2) if a else None
    b = bench.reindex(eq.index).ffill()
    return dict(trades=len(pnl), win_rate=round(100 * len(win) / len(pnl), 1) if pnl else None,
                profit_factor=round(sum(win) / -sum(loss), 2) if sum(loss) < 0 else None,
                avg_win=avg(win), avg_loss=avg(loss), expectancy=avg(pnl), expectancy_r=avg([t["r"] for t in trades]),
                max_drawdown=round(float((eq / eq.cummax() - 1).min() * 100), 1),
                sharpe=round(float(r.mean() / r.std() * np.sqrt(252)), 2) if r.std() > 0 else None,
                sortino=round(float(r.mean() / down * np.sqrt(252)), 2) if down > 0 else None,
                cagr=round(float((eq.iloc[-1] / eq.iloc[0]) ** (1 / years) - 1) * 100, 1),
                avg_hold=avg([t["held"] for t in trades]), max_consecutive_losses=worst,
                exposure=round(float(curve.exposure.mean() * 100), 1),
                nifty_return=round(float(b.iloc[-1] / b.iloc[0] - 1) * 100, 1),
                return_=round(float(eq.iloc[-1] / eq.iloc[0] - 1) * 100, 1),
                nifty_max_drawdown=round(float((b / b.cummax() - 1).min() * 100), 1))


def report(prep, sectors):
    out = {}
    for name, allowed in [("pullback", {"pullback"}), ("breakout", {"breakout"}), ("combined", {"pullback", "breakout"})]:
        trades, curve = backtest(prep, sectors, allowed)
        cut = curve.index[int(len(curve) * .6)]
        # Attribute closed trades to the period in which the signal was entered.
        # A trade opened before the OOS boundary remains an in-sample trade even
        # if its eventual exit occurs during the OOS period.
        part = lambda a, b: metrics(
            [t for t in trades if a <= pd.Timestamp(t["entry_date"]) <= b],
            curve.loc[a:b], prep[1].close
        )
        out[name] = dict(
            all=part(curve.index[0], curve.index[-1]), in_sample=part(curve.index[0], cut), out_of_sample=part(cut, curve.index[-1]),
            by_year={str(y): part(g.index[0], g.index[-1]) for y, g in curve.groupby(curve.index.year)},
            by_entry_regime={k: dict(trades=len(v), expectancy_r=round(float(np.mean(v)), 2))
                             for k in MULT for v in [[t["r"] for t in trades if t["regime"] == k]] if v},
            trades=trades, equity=[[str(d.date()), round(v)] for d, v in curve.equity.items()])
    return out


def main():
    a = argparse.ArgumentParser(); a.add_argument("mode", choices=["signals", "backtest"]); a.add_argument("--years", type=int, default=5)
    args = a.parse_args()
    today = datetime.now(ns.IST).date()
    days = 420 if args.mode == "signals" else 365 * args.years + 320     # extra for the 200-EMA warm-up
    hist = ns.load_history(Path("data"), today, calendar_days=days, offline=args.mode == "signals")
    sectors = ns.load_sectors(Path("sectors.csv")).set_index("symbol").sector.to_dict()
    prep = prepare(hist)
    out = Path("public/data"); out.mkdir(parents=True, exist_ok=True)
    if args.mode == "backtest":
        body = dict(label="BACKTEST, not actual trading", from_=str(hist.date.min().date()), to=str(hist.date.max().date()), results=report(prep, sectors))
        (out / "swing_backtest.json").write_text(json.dumps(body))
        for k, v in body["results"].items():
            print(k, "| out of sample:", v["out_of_sample"])
        return
    data, n, member, rs, rspct, regime = prep
    day = n.index[-1]
    rows = []
    for s in signals_on(day, data, member, rs, rspct, regime, {"pullback", "breakout"}):
        if s["score"] < 55: continue
        x, k = s.pop("x"), 1 / data[s["symbol"]].factor.iloc[-1]       # back to today's market price
        entry = (x.high if s["setup"] == "pullback" else x.close) * k
        risk = 1.5 * x.atr * k
        rows.append(dict(s, date=str(day.date()), grade="Strong" if s["score"] >= 85 else "Good" if s["score"] >= 70 else "Watchlist",
                         entry=round(entry, 2), stop=round(entry - risk, 2), target_2r=round(entry + 2 * risk, 2),
                         inputs={f: round(float(x[f]), 3) for f in ["rsi", "adx", "atr", "volx", "turn20", "hv20"]}))
    (out / "swing_signals.json").write_text(json.dumps(dict(asof=str(day.date()), regime=regime.get(day), signals=rows)))
    log = out / "swing_signal_log.jsonl"
    old = log.read_text() if log.exists() else ""
    if f'"date": "{day.date()}"' not in old:
        log.write_text(old + "".join(json.dumps(r) + "\n" for r in rows))
    print(day.date(), regime.get(day), len(rows), "signals")


if __name__ == "__main__":
    main()
