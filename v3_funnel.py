"""Why does V3 produce few or no trades?  Counts how many stocks each V3 rule removes, month by month.

    python v3_funnel.py --years 5            # needs the NSE bhavcopy cache in ./data (CI: workflow v3-funnel)

It calls the live engine (v3_engine.analyze_data), so the counts cannot drift from the real rules.
Nothing here changes a rule or a threshold; months from OOS_START are marked because they were already viewed.
"""
from __future__ import annotations
import argparse, json
from datetime import datetime
from pathlib import Path
import pandas as pd
import nse_scanner as ns
import v3_engine as v3

SIGNAL_STEP = 5            # same signal dates as v3_backtest
MAX_HOLD = 15
OOS_START = pd.Timestamp("2025-11-13")


def funnel_by_month(prepared, sectors, signal_dates):
    rows = []
    for day in signal_dates:
        try: res = v3.analyze_data(prepared, sectors, {}, asof=day, market_prices=True, top=None)
        except (ValueError, KeyError): continue
        f = res["funnel"]
        rows.append(dict(date=pd.Timestamp(day), month=f"{pd.Timestamp(day):%Y-%m}", regime=f["regime"],
                         breadth=res["regime"].get("breadth_pct"), **f["passed"]))
    d = pd.DataFrame(rows)
    out = []
    for month, g in d.groupby("month"):
        n = len(g)
        row = dict(month=month, signal_dates=n, oos=bool(pd.Timestamp(month + "-01") >= OOS_START.replace(day=1)),
                   regime_days={k: int(v) for k, v in g.regime.value_counts().items()},
                   avg_breadth_pct=round(float(pd.to_numeric(g.breadth).mean()), 1) if g.breadth.notna().any() else None)
        for st in v3.FUNNEL_STAGES: row[st] = round(float(g[st].mean()), 1)          # average stocks still alive per signal date
        row["ready_total"] = int(g.regime_bullish_ready.sum())
        row["eligible_if_regime_ignored_total"] = int(g.score_ok.sum())
        out.append(row)
    return out


def markdown(report):
    st = v3.FUNNEL_STAGES
    head = "| Month | OOS | Regime days | Breadth | " + " | ".join(st) + " | READY (sum) |"
    lines = [head, "|" + "---|" * (len(st) + 5)]
    for r in report:
        reg = ", ".join(f"{k[:4]} {v}" for k, v in r["regime_days"].items())
        lines.append(f"| {r['month']} | {'yes' if r['oos'] else ''} | {reg} | {r['avg_breadth_pct']} | " +
                     " | ".join(str(r[s]) for s in st) + f" | {r['ready_total']} |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--years", type=int, default=5); ap.add_argument("--cache", default="data")
    ap.add_argument("--offline", action="store_true"); ap.add_argument("--out", default="public/data/v3_funnel.json"); a = ap.parse_args()
    hist = ns.load_history(Path(a.cache), datetime.now(ns.IST).date(), calendar_days=365 * a.years + 500, offline=a.offline)
    sd = ns.load_sectors(Path("sectors.csv")); sectors = dict(zip(sd.symbol.astype(str), sd.sector.astype(str)))
    hist = hist.copy(); hist.date = pd.to_datetime(hist.date)
    prepared = {s: v3.indicators(g) for s, g in hist.groupby("symbol") if len(g) >= v3.MIN_BARS}
    ix = next(s for s in ("NIFTY50", "NIFTY 50", "NIFTYBEES") if s in prepared)
    dates = list(prepared[ix].index); signal_dates = dates[210:-MAX_HOLD:SIGNAL_STEP]
    report = funnel_by_month(prepared, sectors, signal_dates)
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(label="Diagnostic only. OOS months were already viewed; do not tune on them.", stages=v3.FUNNEL_STAGES,
                                   oos_start=str(OOS_START.date()), months=report), allow_nan=False))
    print(markdown(report))


if __name__ == "__main__": main()
