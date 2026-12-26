"""V4 data layer: every calendar day, real split/bonus adjustment, integrity checks.

NSE's PREV_CLOSE is NOT adjusted for splits or bonuses (Kotak Bank shows -80% on its 1:5 ex-date),
so V4 adjusts from a corporate-action table and never infers a ratio from prices.
"""
import time, urllib.error
from datetime import date, timedelta
from pathlib import Path
import numpy as np
import pandas as pd
import nse_scanner as ns          # only the download and file-parsing helpers are reused
from v4 import config as C

MANUAL_ACTIONS = Path(__file__).with_name("corporate_actions_manual.csv")


def load_history(cache: Path, start: date, end: date, offline=False, sleep=0.4):
    """All calendar days (NSE holds some weekend sessions). Returns (rows, log)."""
    cache.mkdir(parents=True, exist_ok=True)
    frames, log = [], dict(download_errors=[], bad_files=[])
    d = start
    while d <= end:
        f, none = cache / f"{d:%Y%m%d}.csv", cache / f"{d:%Y%m%d}.none"
        old = (end - d).days > 10
        try:
            if f.exists():
                frames.append(ns.parse_bhav(f.read_bytes(), d))
            elif not offline and not (none.exists() and old):
                raw = ns.http_get(ns.BHAV_URL.format(d=f"{d:%d%m%Y}"))
                day = ns.parse_bhav(raw, d)
                f.write_bytes(raw); frames.append(day); time.sleep(sleep)
        except ns.WrongDateFile:
            none.write_text("wrong-date")
        except urllib.error.HTTPError as e:
            if e.code == 404: none.write_text("holiday")
            else: log["download_errors"].append(f"{d} HTTP {e.code}")
        except Exception as e:
            (log["bad_files"] if f.exists() else log["download_errors"]).append(f"{d} {type(e).__name__}")
        d += timedelta(days=1)
    if not frames:
        raise SystemExit("No bhavcopy data loaded.")
    return pd.concat(frames, ignore_index=True), log


def load_actions(*paths) -> pd.DataFrame:
    """symbol, ex_date, ratio (new shares per old share; 1:5 split = 5, 1:1 bonus = 2). Later files win."""
    frames = [pd.read_csv(p, comment="#") for p in paths if p and Path(p).exists()]
    if not frames:
        return pd.DataFrame(columns=["symbol", "ex_date", "ratio"])
    a = pd.concat(frames, ignore_index=True)
    a["ex_date"] = pd.to_datetime(a.ex_date)
    a = a[(a.ratio > 0) & (a.ratio != 1)]
    return a.drop_duplicates(["symbol", "ex_date"], keep="last")


def fetch_actions(symbols, path: Path, budget_s=3600):
    """Splits and bonuses from Yahoo (which records both as splits). Delisted names may be missing."""
    import yfinance as yf
    path.parent.mkdir(parents=True, exist_ok=True)
    done_file = path.with_suffix(".checked")
    today, checked = date.today(), {}
    if done_file.exists():
        checked = dict(l.split(",") for l in done_file.read_text().split() if "," in l)
    rows = pd.read_csv(path).to_dict("records") if path.exists() else []
    t0, fails = time.time(), 0
    for s in symbols:
        if s in checked and (today - date.fromisoformat(checked[s].split(":")[-1])).days < 7: continue
        if time.time() - t0 > budget_s or fails >= 15: break
        try:
            t = yf.Ticker(f"{s}.NS")
            if t.history(period="5d").empty:                  # delisted or renamed: Yahoo cannot tell us
                checked[s] = "unknown:" + today.isoformat(); time.sleep(0.5); continue
            for when, ratio in t.splits.items():
                rows.append(dict(symbol=s, ex_date=f"{when:%Y-%m-%d}", ratio=float(ratio), note="yahoo"))
            checked[s], fails = today.isoformat(), 0
        except Exception:
            fails += 1
        time.sleep(0.5)
    pd.DataFrame(rows, columns=["symbol", "ex_date", "ratio", "note"]).drop_duplicates(["symbol", "ex_date"], keep="last").to_csv(path, index=False)
    done_file.write_text("\n".join(f"{k},{v}" for k, v in sorted(checked.items())))
    return checked


def action_coverage(symbols, path: Path):
    """(share of symbols looked up, share Yahoo did not know)."""
    f = path.with_suffix(".checked")
    seen = dict(l.split(",") for l in f.read_text().split() if "," in l) if f.exists() else {}
    n = max(len(symbols), 1)
    return sum(s in seen for s in symbols) / n, sum(seen.get(s, "").startswith("unknown") for s in symbols) / n


def integrity(hist: pd.DataFrame):
    """Drop impossible rows (never repair or zero-fill them) and report what was found."""
    h = hist.copy()
    h["date"] = pd.to_datetime(h.date)
    px = h[["open", "high", "low", "close"]]
    bad_ohlc = px.isna().any(axis=1) | (px <= 0).any(axis=1) | (h.high < px[["open", "close", "low"]].max(axis=1) - 1e-9) \
        | (h.low > px[["open", "close"]].min(axis=1) + 1e-9)
    bad_vol = h.qty.isna() | (h.qty <= 0) | h.turnover_cr.isna()
    dup = h.duplicated(["symbol", "date"], keep="last")
    report = dict(rows=int(len(h)), duplicate_candles=int(dup.sum()), invalid_ohlc=int((bad_ohlc & ~dup).sum()),
                  invalid_volume=int((bad_vol & ~dup & ~bad_ohlc).sum()))
    h = ns.drop_repeated_days(h[~(bad_ohlc | bad_vol | dup)].sort_values(["symbol", "date"]).reset_index(drop=True))
    sessions = pd.DatetimeIndex(sorted(h.date.unique()))
    report.update(sessions=len(sessions), weekend_sessions=[f"{d:%Y-%m-%d}" for d in sessions if d.weekday() >= 5],
                  first=f"{sessions[0]:%Y-%m-%d}", last=f"{sessions[-1]:%Y-%m-%d}",
                  missing_sessions_suspected=[[f"{a:%Y-%m-%d}", f"{b:%Y-%m-%d}", round(s, 2)]
                                              for a, b, s in ns.find_missing_sessions(h, share=0.6)])
    span = {s: (g.date.iloc[0], g.date.iloc[-1], len(g)) for s, g in h.groupby("symbol")}
    missing = sum(int(sessions.searchsorted(b, "right") - sessions.searchsorted(a)) - n for a, b, n in span.values())
    report["missing_candles_within_listing"] = int(missing)
    return h, report


def adjust(g: pd.DataFrame, actions: pd.DataFrame):
    """One symbol, sorted by date. Adjusted price = traded price * factor, factor anchored at the first bar,
    so later events never change earlier values. Returns (frame, events)."""
    g = g.set_index("date")
    factor = pd.Series(1.0, index=g.index)
    events = []
    for a in actions.itertuples():
        i = int(g.index.searchsorted(a.ex_date))
        if i <= 0 or i >= len(g): continue
        seen = g.open.iloc[i] / g.close.iloc[i - 1]
        ok = abs(seen * a.ratio - 1) <= 0.25          # the table must agree with what the price did
        events.append(dict(symbol=g.symbol.iloc[0], date=f"{g.index[i]:%Y-%m-%d}", ratio=float(a.ratio),
                           observed=round(float(seen), 4), applied=bool(ok)))
        if ok: factor.iloc[i:] *= a.ratio
    out = pd.DataFrame({c: g[c] * factor for c in ("open", "high", "low", "close")})
    out["factor"] = factor
    out["qty"] = g.qty / factor
    out["turnover_cr"] = g.turnover_cr
    gap = out.open / out.close.shift()
    out["jump"] = (gap < C.GAP["unexplained_low"]) | (gap > C.GAP["unexplained_high"])
    return out, events
