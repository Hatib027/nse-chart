"""Explain why a stock's adjusted price scale differs from its traded price.   python data_audit.py BANKBARODA [--cache data]

Lists every date where NSE's PREV_CLOSE differs from the previous cached close (corporate-action adjustment,
or a session missing from the cache) and the cumulative scale factor they produce."""
import argparse
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import nse_scanner as ns


def audit_symbol(hist: pd.DataFrame, symbol: str, tol=0.002) -> pd.DataFrame:
    g = hist[hist.symbol == symbol].sort_values("date").reset_index(drop=True)
    last_close = g.close.shift()
    jump = g.prev_close / last_close - 1
    ev = g[jump.abs() > tol].assign(prev_cached_close=last_close, prev_close_vs_cached=jump)
    ev = ev[["date", "prev_cached_close", "prev_close", "close", "prev_close_vs_cached"]].copy()
    ev["cause"] = np.where(ev.prev_close_vs_cached.abs() > 0.25, "likely split/bonus or missing sessions", "dividend/other adjustment or a missing session")
    return ev


def scale_factor(hist: pd.DataFrame, symbol: str) -> float:
    """today's adjusted-scale price divided by today's traded price when the series is anchored at its first bar."""
    g = hist[hist.symbol == symbol].sort_values("date")
    level = (g.close / g.prev_close.replace(0, np.nan)).fillna(1.0).cumprod()
    return float((level / g.close).iloc[-1] / (level / g.close).iloc[0])


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("symbol"); ap.add_argument("--cache", default="data")
    ap.add_argument("--days", type=int, default=520); a = ap.parse_args()
    hist = ns.load_history(Path(a.cache), datetime.now(ns.IST).date(), calendar_days=a.days, offline=True)
    print(f"{a.symbol}: scale factor {scale_factor(hist, a.symbol):.4f} over {hist[hist.symbol == a.symbol].shape[0]} bars")
    print(audit_symbol(hist, a.symbol).to_string(index=False))
    for d0, d1, share in ns.find_missing_sessions(hist):
        print(f"MISSING SESSION between {d0:%Y-%m-%d} and {d1:%Y-%m-%d}: {share:.0%} of symbols break")


if __name__ == "__main__": main()
