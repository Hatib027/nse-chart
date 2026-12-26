"""Exit-rule comparison for V3 (V2 as reference) on the DEVELOPMENT SET ONLY.

No bar after DEV_END is ever loaded, so the out-of-sample period cannot influence anything.
Entry rules are the existing ones; only stop, target, trailing exit, hold and (variant C) a gate differ.
Costs: 0.3% fees plus 0.1% slippage on EACH side = 0.8% round trip. 0.5% (v3_backtest.py) is shown for comparison.
Usage: python v3_variants.py [--offline]
"""
import argparse, json, os
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pandas as pd
import nse_scanner as ns
import v3_engine as v3
import v3_backtest as bt

DEV_START, DEV_END = pd.Timestamp("2021-09-28"), pd.Timestamp("2025-11-17")
WARMUP, STEP = 210, 5
FEES = 0.006                # 0.3% per side; with 0.1% slippage per side this is 0.8% round trip
VARIANTS = {
    "Baseline":   dict(stop=1.5, target=2,    hold=15, trail=False, gate=False),
    "A":          dict(stop=2.0, target=3,    hold=40, trail=False, gate=False),
    "B":          dict(stop=2.0, target=None, hold=60, trail=True,  gate=False),
    "C":          dict(stop=2.0, target=None, hold=60, trail=True,  gate=True),
}
LAST_HOLD = max(v["hold"] for v in VARIANTS.values())


def simulate(d, day, atr, v, cost=FEES, slip=bt.SLIPPAGE_PER_SIDE):
    """d: adjusted indicator frame indexed by date; atr: signal-day ATR on the same adjusted scale."""
    if day not in d.index or not np.isfinite(atr) or atr <= 0: return None
    i = d.index.get_loc(day)
    fwd = d.iloc[i + 1:i + 1 + v["hold"]]
    if len(fwd) == 0: return None
    raw = float(fwd.open.iloc[0]); entry = raw * (1 + slip)
    if not np.isfinite(entry) or entry > float(d.close.iloc[i]) + 1.5 * atr: return None   # existing gap filter
    risk = v["stop"] * atr; stop = entry - risk
    target = entry + v["target"] * risk if v["target"] else None
    peak, trail_atr = entry, atr
    px, why, held = float(fwd.close.iloc[-1]), "TIME", len(fwd)
    for n, b in enumerate(fwd.itertuples(), 1):
        if b.low <= stop:                                   # stop wins if both trade in one candle
            px, why, held = min(b.open, stop), "STOP", n; break
        if target and b.high >= target:
            px, why, held = max(b.open, target), "TARGET", n; break
        if v["trail"]:
            if b.close < b.ema20:
                px, why, held = b.close, "EMA20", n; break
            peak = max(peak, b.high)
            trail_atr = b.atr if np.isfinite(b.atr) else trail_atr
            stop = max(stop, peak - 2 * trail_atr)          # applies from the next bar; never moves down
    exit_px = float(px) * (1 - slip)
    return {"signal_date": str(day.date()), "entry_date": str(fwd.index[0].date()), "exit_date": str(fwd.index[held - 1].date()),
            "gross_return": float(px) / raw - 1, "net_return": exit_px / entry - 1 - cost,
            "r": (exit_px - entry - cost * entry) / risk, "gross_r": (float(px) - raw) / risk, "reason": why, "holding_days": held}


def stats(trades):
    s = bt._stats(trades)
    s["gross_avg_return_pct"] = round(float(np.mean([t["gross_return"] for t in trades])) * 100, 3) if trades else None
    s["expectancy_r_at_0.5pct"] = round(float(np.mean([t["r_old_cost"] for t in trades])), 3) if trades else None
    s["gross_r"] = round(float(np.mean([t["gross_r"] for t in trades])), 3) if trades else None
    return s


def signal_grid(dates):
    """Same 5-session grid as v3_backtest; every signal has LAST_HOLD bars left inside the development set."""
    i0 = int(np.searchsorted(dates, np.datetime64(DEV_START)))
    if i0 < WARMUP: raise ValueError("Not enough history before the development start")
    return i0, [pd.Timestamp(x) for x in dates[i0:-LAST_HOLD:STEP]]


def run(hist, sectors):
    hist = hist.copy(); hist["date"] = pd.to_datetime(hist.date)
    hist = hist[hist.date <= DEV_END]                       # the guard against looking out of sample
    dates = np.sort(hist.date.unique())
    i0, days = signal_grid(dates)
    hist = hist[hist.date >= dates[i0 - WARMUP]]
    frames = {s: v3.indicators(g) for s, g in hist.groupby("symbol")}
    sizes = hist.groupby("symbol").size()
    prepared = {s: d for s, d in frames.items() if sizes[s] >= v3.MIN_BARS}
    if "NIFTYBEES" not in frames: raise ValueError("NIFTYBEES history is required")
    nifty = frames["NIFTYBEES"]
    args = SimpleNamespace(min_price=20.0, min_turnover_cr=5.0, account=bt.CAPITAL, max_risk_pct=.5,
                           slippage_pct=bt.SLIPPAGE_PER_SIDE * 100, hold=bt.MAX_HOLD, bt_days=100, bt_step=STEP)
    sector_frame = pd.DataFrame({"symbol": list(sectors), "sector": list(sectors.values())})
    signals, blocked, failed = {"V3": [], "V2": []}, {"V3": 0, "V2": 0}, 0
    for k, day in enumerate(days, 1):
        picks = {"V3": [(r["symbol"], r["atr"]) for r in bt._pick_v3(prepared, sectors, {}, day)], "V2": []}
        past = hist[(hist.date <= day) & (hist.date > day - pd.Timedelta(days=420))]
        recent = past.groupby("symbol").tail(20).groupby("symbol").agg(turn=("turnover_cr", "mean"), close=("close", "last"))
        past = past[past.symbol.isin(recent[(recent.turn >= 5) & (recent.close >= 20)].index)]
        try:
            df = ns.build(past, sector_frame, args, deals=None)[0]
            picks["V2"] = [(df.at[i, "symbol"], df.at[i, "atr"]) for i in ns.pick_overall_v2(df, n=5, per_sector=2)]
        except Exception as exc:
            failed += 1
            if failed == 1: print(f"V2 failed on {day.date()}: {exc}", flush=True)
        breadth = v3.market_regime(prepared, day)["breadth_pct"]
        gate = (breadth is not None and breadth >= 45) or (
            day in nifty.index and nifty.close[day] > nifty.ema50[day])
        for book, rows in picks.items():
            for sym, atr in rows:
                d = frames[sym]
                if day not in d.index: continue
                signals[book].append((sym, day, float(atr) * float(d.factor[day]), bool(gate)))
                blocked[book] += not gate
        if k % 25 == 0: print(f"processed {k}/{len(days)} signal dates", flush=True)
    if failed > len(days) // 10: raise RuntimeError(f"V2 failed on {failed} signal dates; no report written")

    results = {}
    for book, sig in signals.items():
        for name, v in VARIANTS.items():
            trades = []
            for sym, day, atr, gate in sig:
                if v["gate"] and not gate: continue
                t = simulate(frames[sym], day, atr, v)
                if not t: continue
                t["r_old_cost"] = simulate(frames[sym], day, atr, v, cost=bt.ROUND_TRIP_COST)["r"]
                if t["entry_date"] in nifty.index.strftime("%Y-%m-%d"):
                    a, b = pd.Timestamp(t["entry_date"]), pd.Timestamp(t["exit_date"])
                    t["nifty_same_window"] = float(nifty.close.asof(b) / nifty.open.asof(a) - 1)
                trades.append(t)
            s = stats(trades)
            same = [t["nifty_same_window"] for t in trades if "nifty_same_window" in t]
            s["nifty_same_window_avg_pct"] = round(float(np.mean(same)) * 100, 3) if same else None
            results[f"{book} {name}"] = s

    start = nifty.index[nifty.index > days[0]][0]
    path = nifty.close[start:] / nifty.open[start]
    years = (path.index[-1] - start).days / 365.25
    benchmark = {"from": str(start.date()), "to": str(path.index[-1].date()),
                 "total_return_pct": round(float(path.iloc[-1] - 1) * 100, 2),
                 "cagr_pct": round(float(path.iloc[-1] ** (1 / years) - 1) * 100, 2),
                 "max_drawdown_pct": round(float((path / path.cummax().clip(lower=1) - 1).min()) * 100, 2)}
    return {"development": [str(DEV_START.date()), str(DEV_END.date())], "last_signal": str(days[-1].date()),
            "signals_blocked_by_gate": blocked, "results": results, "niftybees_buy_and_hold": benchmark}


def reason(s):
    """Why a run lost money: the entries themselves, or what trading them costs."""
    if not s["trades"]: return "no trades, so nothing can be concluded"
    if s["gross_r"] <= 0:
        return f"weak entry/exit edge: loses even before costs (gross {s['gross_r']}R, win rate {s['win_rate']}%)"
    return f"cost drag: {s['gross_r']}R before costs becomes {s['expectancy_r']}R after (win rate {s['win_rate']}%)"


def report(out):
    cols = [("Trades", "trades"), ("Win %", "win_rate"), ("Gross %", "gross_avg_return_pct"), ("Net %", "net_avg_return_pct"),
            ("Exp. R", "expectancy_r"), ("Gross R", "gross_r"), ("R at 0.5%", "expectancy_r_at_0.5pct"), ("PF", "profit_factor"),
            ("Max DD %", "max_drawdown_pct"), ("Avg hold", "avg_holding_days"), ("NIFTY same window %", "nifty_same_window_avg_pct")]
    lines = [f"## Development set only: {out['development'][0]} to {out['development'][1]} (last signal {out['last_signal']})", "",
             "| Run | " + " | ".join(c for c, _ in cols) + " |", "|---" * (len(cols) + 1) + "|"]
    lines += [f"| {name} | " + " | ".join(str(s.get(k)) for _, k in cols) + " |" for name, s in out["results"].items()]
    lines += ["", f"NIFTYBEES buy-and-hold: {out['niftybees_buy_and_hold']}",
              f"Signals blocked by the variant C gate: {out['signals_blocked_by_gate']}", ""]
    good = [n for n, s in out["results"].items() if (s["expectancy_r"] or 0) > 0]
    if good:
        lines.append("Positive net expectancy after 0.8% costs. Paper-trade candidates only; the live model is unchanged:")
        lines += [f"- {n}: {out['results'][n]['expectancy_r']}R over {out['results'][n]['trades']} trades" for n in good]
    else:
        lines.append("NONE of the runs achieved positive net expectancy R after 0.8% costs.")
    lines += [f"- {n} failed: {reason(s)}" for n, s in out["results"].items() if n not in good]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="data"); ap.add_argument("--sectors", default="sectors.csv")
    ap.add_argument("--offline", action="store_true"); ap.add_argument("--out", default="public/data/v3_variants.json")
    a = ap.parse_args()
    hist = ns.load_history(Path(a.cache), DEV_END.date(), calendar_days=(DEV_END.date() - date(2020, 8, 1)).days, offline=a.offline)
    sd = ns.load_sectors(Path(a.sectors))
    result = run(hist, dict(zip(sd.symbol.astype(str), sd.sector.astype(str))))
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, separators=(",", ":")))
    text = report(result); print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as h: h.write(text + "\n")


if __name__ == "__main__":
    main()
