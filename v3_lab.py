"""V3 experiment lab: test a FIXED list of rule variants side by side. It never changes the live scan.

A variant is worth adopting only if it makes money after costs AND beats holding NIFTYBEES,
both in the development period and in the later holdout period. Do not add variants until one
passes and then trust it: the more you try, the more likely a pass is just luck.
"""
from __future__ import annotations
import argparse, json, os
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import nse_scanner as ns
import v3_engine as v3
from v3_backtest import SLIPPAGE_PER_SIDE, ROUND_TRIP_COST, SIGNAL_STEP, _stats

TOP_N = 5
LONGEST_HOLD = 60
HOLDOUT_FRACTION = 0.30
MIN_DEV_TRADES, MIN_HOLDOUT_TRADES = 100, 30

FIXED = {"stop": 1.5, "target": 2.0, "hold": 15, "trail": None, "limit": False}
TRAIL = {"stop": 2.5, "target": None, "hold": 60, "trail": 2.5, "limit": False}

# name: (description, signal filter, exit rules). Written down before seeing any result.
VARIANTS = {
    "A_current":   ("Current V3: bullish market, confirmed setup, score 65+", "ready", FIXED),
    "B_trail":     ("Current signals, 2.5 ATR trailing stop, no fixed target, up to 60 days", "ready", TRAIL),
    "C_wide":      ("Current signals, 2.5 ATR stop, 2R target, up to 30 days", "ready",
                    {**FIXED, "stop": 2.5, "hold": 30}),
    "D_leaders":   ("Current signals, only top 20% by 6-month return, trailing stop", "ready_leader", TRAIL),
    "E_wider_mkt": ("Leaders, market rule = NIFTY above EMA200 and breadth 50%+, trailing stop", "broad_leader", TRAIL),
    "F_pullback":  ("Current rules, pullback and retest setups only", "ready_pullback", FIXED),
    "G_limit":     ("Current signals, buy only at signal close or lower next day", "ready", {**FIXED, "limit": True}),
    "H_momentum":  ("Control: 5 strongest 6-month stocks while NIFTY is above EMA200, no V3 setup", "momentum", TRAIL),
}


def simulate(g, sessions, day, atr, rule):
    """One trade on split-adjusted bars. Entry next session; a stop wins over a target in the same candle."""
    if g is None or day not in g.index or not np.isfinite(atr) or atr <= 0: return None
    i = g.index.get_loc(day); si = sessions.get_loc(day)
    if i + 1 >= len(g) or si + 1 >= len(sessions) or g.index[i + 1] != sessions[si + 1]: return None
    signal_close = float(g.close.iloc[i])
    fwd = g.iloc[i + 1:i + 1 + rule["hold"]]
    first = fwd.iloc[0]
    if rule["limit"]:
        if not float(first.low) <= signal_close: return None
        entry = min(float(first.open), signal_close) * (1 + SLIPPAGE_PER_SIDE)
    else:
        entry = float(first.open) * (1 + SLIPPAGE_PER_SIDE)
        if entry > signal_close + 1.5 * atr: return None
    if not np.isfinite(entry) or entry <= 0: return None
    risk = rule["stop"] * atr
    stop = entry - risk
    target = entry + rule["target"] * risk if rule["target"] else None
    exit_px, exit_day, best = float(fwd.close.iloc[-1]), fwd.index[-1], entry
    for bar_day, bar in fwd.iterrows():
        if float(bar.low) <= stop:
            exit_px, exit_day = min(float(bar.open), stop), bar_day; break
        if target is not None and float(bar.high) >= target:
            exit_px, exit_day = max(float(bar.open), target), bar_day; break
        if rule["trail"]:                       # raised after the close, so it applies from the next bar
            best = max(best, float(bar.close))
            stop = max(stop, best - rule["trail"] * atr)
    exit_px *= 1 - SLIPPAGE_PER_SIDE
    net = (exit_px - entry) / entry - ROUND_TRIP_COST
    return {"signal_date": day, "entry_date": fwd.index[0], "exit_date": exit_day, "net_return": float(net),
            "r": float(net * entry / risk), "holding_days": int(fwd.index.get_loc(exit_day)) + 1}


def picks_for(kind, rows, momentum, regime, index_row):
    """Symbols and ATRs a variant would buy on one signal date, best first."""
    above200 = bool(index_row.close > index_row.ema200)
    if kind == "momentum":
        return [(s, a) for s, _, a in momentum[:TOP_N]] if above200 else []
    leaders = {s for s, pct, _ in momentum if pct >= 0.80}
    confirmed = [r for r in rows if r["eligible"]]      # same stock-level rules as the live scan (score, ADX/DI, 2R room)
    bullish = regime["classification"] == "BULLISH"
    if kind == "broad_leader":
        ok = above200 and (regime["breadth_pct"] or 0) >= 50
        chosen = [r for r in confirmed if r["symbol"] in leaders] if ok else []
    elif not bullish:
        chosen = []
    elif kind == "ready_leader":
        chosen = [r for r in confirmed if r["symbol"] in leaders]
    elif kind == "ready_pullback":
        chosen = [r for r in confirmed if r["setup"] in ("PULLBACK", "BREAKOUT_RETEST")]
    else:
        chosen = confirmed
    chosen.sort(key=lambda r: -r["score"])
    return [(r["symbol"], float(r["atr"] or 0)) for r in chosen]


def summarise(trades, bench):
    s = _stats(trades)
    if trades:
        excess = [t["net_return"] - (bench.close[t["exit_date"]] / bench.open[t["entry_date"]] - 1) for t in trades]
        s["excess_vs_nifty_pct"] = round(float(np.mean(excess) * 100), 3)
    else:
        s["excess_vs_nifty_pct"] = None
    return s


def passes(dev, hold, by_year):
    if dev["trades"] < MIN_DEV_TRADES or hold["trades"] < MIN_HOLDOUT_TRADES: return False
    if not all(x["avg_r"] > 0 and x["excess_vs_nifty_pct"] > 0 for x in (dev, hold)): return False
    return sum(v["avg_r"] > 0 for v in by_year.values()) >= 0.7 * len(by_year)


def run(hist, sectors, fundamentals):
    hist = hist.copy(); hist.date = pd.to_datetime(hist.date)
    prepared = {s: v3.indicators(g) for s, g in hist.groupby("symbol") if len(g) >= v3.MIN_BARS}
    index_symbol = next(s for s in ("NIFTY50", "NIFTY 50", "NIFTYBEES") if s in prepared)
    bench = prepared[index_symbol]
    sessions = pd.DatetimeIndex(bench.index)
    signal_dates = sessions[210:-(LONGEST_HOLD + 1):SIGNAL_STEP]
    if len(signal_dates) < 50: raise ValueError("Not enough history for a meaningful comparison")
    trades = {name: [] for name in VARIANTS}
    busy_until = {name: {} for name in VARIANTS}
    for i, day in enumerate(signal_dates):
        result = v3.analyze_data(prepared, sectors, {}, asof=day, top=None)
        rows = result["candidates"]
        strength = []
        for s, g in prepared.items():
            if s not in sectors or day not in g.index: continue
            x = g.loc[day]
            if np.isfinite(x.ret126) and np.isfinite(x.atr) and x.turn20 >= v3.MIN_TURNOVER_CR:
                strength.append((s, float(x.ret126), float(x.atr)))
        strength.sort(key=lambda t: -t[1])
        momentum = [(s, 1 - n / len(strength), a) for n, (s, _, a) in enumerate(strength)]
        for name, (_, kind, rule) in VARIANTS.items():
            taken = 0
            for symbol, atr in picks_for(kind, rows, momentum, result["regime"], bench.loc[day]):
                if taken == TOP_N: break
                if symbol in busy_until[name] and busy_until[name][symbol] >= day: continue   # already held
                trade = simulate(prepared.get(symbol), sessions, day, atr, rule)
                if not trade: continue
                trades[name].append(trade); busy_until[name][symbol] = trade["exit_date"]; taken += 1
        if (i + 1) % 25 == 0: print(f"processed {i+1}/{len(signal_dates)} signal dates", flush=True)
    holdout_start = signal_dates[int(len(signal_dates) * (1 - HOLDOUT_FRACTION))]
    out = {}
    for name, (description, _, _) in VARIANTS.items():
        dev = summarise([t for t in trades[name] if t["signal_date"] < holdout_start], bench)
        hold = summarise([t for t in trades[name] if t["signal_date"] >= holdout_start], bench)
        years = sorted({t["signal_date"].year for t in trades[name]})
        by_year = {str(y): summarise([t for t in trades[name] if t["signal_date"].year == y], bench) for y in years}
        out[name] = {"description": description, "development": dev, "holdout": hold, "by_year": by_year,
                     "passes": passes(dev, hold, by_year)}
    return {"from": str(signal_dates[0].date()), "to": str(signal_dates[-1].date()),
            "holdout_from": str(holdout_start.date()), "variants": out,
            "warning": "Past-data research on today's sector list (survivorship bias). Eight variants were tried."}


def table(report):
    lines = [f"Period {report['from']} to {report['to']}, holdout from {report['holdout_from']}", "",
             "| Variant | Dev trades | Dev avg R | Dev vs NIFTY % | Holdout trades | Holdout avg R | Holdout vs NIFTY % | Pass |",
             "|---|---|---|---|---|---|---|---|"]
    for name, v in report["variants"].items():
        d, h = v["development"], v["holdout"]
        lines.append(f"| {name} | {d['trades']} | {d['avg_r']} | {d['excess_vs_nifty_pct']} | {h['trades']} | "
                     f"{h['avg_r']} | {h['excess_vs_nifty_pct']} | {'YES' if v['passes'] else 'no'} |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--years", type=int, default=5)
    ap.add_argument("--cache", default="data"); ap.add_argument("--offline", action="store_true")
    ap.add_argument("--out", default="public/data/v3_lab.json"); a = ap.parse_args()
    end = datetime.now(ns.IST).date()
    hist = ns.load_history(Path(a.cache), end, calendar_days=365 * a.years + 500, offline=a.offline)
    sd = ns.load_sectors(Path("sectors.csv"))
    report = run(hist, dict(zip(sd.symbol.astype(str), sd.sector.astype(str))), {})
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, allow_nan=False, indent=1))
    text = table(report); print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(text + "\n")


if __name__ == "__main__": main()
