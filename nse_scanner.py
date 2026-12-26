#!/usr/bin/env python3
"""
NSE end-of-day scanner  (run daily after ~6:15 PM IST)

Pipeline
  1. Download NSE full bhavcopy (price + volume + DELIVERY data) for the last ~120 days (cached).
  2. Sector engine  : 1-month sector momentum, breadth, money-flow  -> LEADING / IMPROVING / WEAKENING / LAGGING
  3. Whale engine   : volume spike + delivery spike + big average trade size + accumulation days
  4. Hype engine    : price/volume frenzy with LOW delivery (speculative, avoid chasing)
  5. Trend + Safety : EMA stack, RSI, ATR%, liquidity, extension, delivery quality
  6. Swing planner  : entry / stop / T1 / T2 / T3 / risk-reward / position size
  7. Writes out/latest.json (+ CSVs) that dashboard.html reads.

Usage
  python nse_scanner.py                 # live: fetch from NSE
  python nse_scanner.py --demo          # synthetic data, no network (for testing the dashboard)
  python nse_scanner.py --capital 500000 --risk-pct 1

Only needs: pandas, numpy  (stdlib urllib for download).
NOT investment advice. Whale = *inferred* from volume/delivery footprints, not actual identities.
"""
import argparse, hashlib, io, json, sqlite3, sys, time, urllib.request, urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

BHAV_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d}.csv"
BULK_URL = "https://nsearchives.nseindia.com/content/equities/bulk.csv"
BLOCK_URL = "https://nsearchives.nseindia.com/content/equities/block.csv"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Accept": "text/csv,*/*",
    "Referer": "https://www.nseindia.com/",
}
# Sector constituent lists (niftyindices.com). Used once to build sectors.csv; edit freely.
SECTOR_LISTS = {
    "Bank": "ind_niftybanklist.csv", "IT": "ind_niftyitlist.csv", "Auto": "ind_niftyautolist.csv",
    "Pharma": "ind_niftypharmalist.csv", "FMCG": "ind_niftyfmcglist.csv", "Metal": "ind_niftymetallist.csv",
    "Realty": "ind_niftyrealtylist.csv", "Energy": "ind_niftyenergylist.csv",
    "Fin Services": "ind_niftyfinancelist.csv", "Media": "ind_niftymedialist.csv",
    "PSU Bank": "ind_niftypsubanklist.csv", "Healthcare": "ind_niftyhealthcarelist.csv",
    "Consumer Durables": "ind_niftyconsumerdurableslist.csv", "Oil & Gas": "ind_niftyoilgaslist.csv",
}
MIN_HISTORY = 50
MARKER_TRUST_DAYS = 10     # "holiday" markers younger than this are re-checked, never trusted
MAX_POSITION = 0.30        # max share of the account in one stock
COST = 0.0030              # round trip: STT, stamp duty, brokerage, GST
POT_HOLDS = (20, 30)       # extra horizons for mean-reversion setups
MIN_ADTV_CR = 5.0           # 20-day average turnover below this is "thin"
GAP_SIZE, GAP_LIMIT = 0.03, 3   # 3 or more opening gaps below -3% in 60 sessions = gap risk
MAX_ADTV_SHARE = 0.01       # a position is never more than 1% of average daily turnover
WARN = []


def warn(msg):
    WARN.append(msg.strip()[:160]); print(msg, file=sys.stderr)


IST = timezone(timedelta(hours=5, minutes=30))   # NSE time; CI runners are UTC, so never trust the local clock


# ───────────────────────── data layer ─────────────────────────
def http_get(url, timeout=25, tries=3):
    """GET with retry/backoff on transient errors. 404 is raised immediately (holiday / not published)."""
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404 or k == tries - 1:
                raise
        except Exception:
            if k == tries - 1:
                raise
        time.sleep(2 * (k + 1))


class WrongDateFile(ValueError):
    """NSE served a file whose own trade date is not the date in the URL (holiday copy / placeholder)."""


def parse_bhav(raw: bytes, d: date) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw), skipinitialspace=True)
    df.columns = [c.strip().upper() for c in df.columns]
    if "DATE1" in df.columns:                      # trade date printed inside the file, e.g. " 24-Dec-2026"
        inside = pd.to_datetime(df["DATE1"].astype(str).str.strip(), format="%d-%b-%Y", errors="coerce").dropna()
        if len(inside) and inside.mode().iloc[0].date() != d:
            raise WrongDateFile(f"file for {d} contains trade date {inside.mode().iloc[0]:%d-%b-%Y}")
    df = df[df["SERIES"].astype(str).str.strip() == "EQ"].copy()
    num = ["PREV_CLOSE", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE",
           "TTL_TRD_QNTY", "TURNOVER_LACS", "NO_OF_TRADES", "DELIV_QTY", "DELIV_PER"]
    for c in num:
        df[c] = pd.to_numeric(df[c].astype(str).str.strip().replace("-", np.nan), errors="coerce")
    df["SYMBOL"] = df["SYMBOL"].astype(str).str.strip()
    out = pd.DataFrame({
        "symbol": df["SYMBOL"], "date": pd.Timestamp(d),
        "open": df["OPEN_PRICE"], "high": df["HIGH_PRICE"], "low": df["LOW_PRICE"],
        "close": df["CLOSE_PRICE"], "prev_close": df["PREV_CLOSE"],
        "qty": df["TTL_TRD_QNTY"], "turnover_cr": df["TURNOVER_LACS"] / 100.0,
        "trades": df["NO_OF_TRADES"], "deliv_qty": df["DELIV_QTY"], "deliv_per": df["DELIV_PER"],
    })
    return out.dropna(subset=["close", "qty"])


def load_history(cache: Path, end: date, calendar_days=330, polite_sleep=0.6, offline=False) -> pd.DataFrame:
    cache.mkdir(parents=True, exist_ok=True)
    frames, d = [], end
    while d >= end - timedelta(days=calendar_days):
        if d.weekday() < 5:
            f, none = cache / f"{d:%Y%m%d}.csv", cache / f"{d:%Y%m%d}.none"
            cached = f.exists()
            # a "no data" marker is trusted only once the date is old; recent dates are re-checked every run
            marker = none.exists() and (end - d).days > MARKER_TRUST_DAYS
            if cached:
                try:
                    frames.append(parse_bhav(f.read_bytes(), d))
                except Exception as e:          # damaged or non-CSV file in the cache: drop it and fetch again
                    warn(f"  ! {d} unreadable cache file removed ({type(e).__name__})")
                    f.unlink()
                    cached = False
            if not cached and not marker and not offline:
                try:
                    raw = http_get(BHAV_URL.format(d=f"{d:%d%m%Y}"))
                    day = parse_bhav(raw, d)    # parse first, so a bad download is never cached
                    f.write_bytes(raw)
                    frames.append(day)
                    time.sleep(polite_sleep)
                except WrongDateFile as e:      # holiday served as a copy of another day: not a session
                    warn(f"  ! {d} ignored: {e}")
                    if d != end:
                        none.write_text("wrong-date")
                except urllib.error.HTTPError as e:
                    if e.code == 404:           # holiday / not yet published
                        if d != end:            # today's file may simply not be out yet
                            none.write_text("holiday")
                    else:
                        warn(f"  ! {d} HTTP {e.code}")
                except Exception as e:
                    warn(f"  ! {d} {e}")
        d -= timedelta(days=1)
    if not frames:
        sys.exit("No bhavcopy data loaded. Check network / NSE availability.")
    hist = drop_repeated_days(pd.concat(frames).sort_values(["symbol", "date"]).reset_index(drop=True))
    for d0, d1, share in find_missing_sessions(hist):
        warn(f"  ! sessions missing between {d0:%d-%b-%Y} and {d1:%d-%b-%Y} ({share:.0%} of prev_close values break)")
    return hist


def find_missing_sessions(hist: pd.DataFrame, tol=0.005, share=0.25):
    """Consecutive cached dates whose prev_close does not match the earlier date's close for most symbols.

    On a genuine holiday gap prev_close equals the last close. If a real session is absent from the cache,
    most symbols break, and any return series chained through that gap silently loses that day's move."""
    out, dates = [], sorted(hist.date.unique())
    by = {d: g.set_index("symbol") for d, g in hist.groupby("date")}
    for d0, d1 in zip(dates, dates[1:]):
        j = by[d0][["close"]].join(by[d1][["prev_close"]], how="inner").dropna()
        if len(j) < 20: continue
        broken = float((abs(j.prev_close / j.close - 1) > tol).mean())
        if broken > share: out.append((pd.Timestamp(d0), pd.Timestamp(d1), broken))
    return out


def drop_repeated_days(hist: pd.DataFrame) -> pd.DataFrame:
    """Drop a day whose prices and volumes are all identical to the day before (a holiday served as a copy)."""
    sig = {d: int(pd.util.hash_pandas_object(g[["symbol", "close", "qty"]], index=False).sum())
           for d, g in hist.groupby("date")}
    days = sorted(sig)
    copies = [d for prev, d in zip(days, days[1:]) if sig[d] == sig[prev]]
    for d in copies:
        warn(f"  ! {d:%d-%b-%Y} repeats the previous session; ignored")
    return hist[~hist.date.isin(copies)].reset_index(drop=True)


def load_sectors(path: Path) -> pd.DataFrame:
    if not path.exists():
        print("Building sectors.csv from niftyindices.com ...")
        rows = []
        for sec, fn in SECTOR_LISTS.items():
            try:
                raw = http_get(f"https://niftyindices.com/IndexConstituent/{fn}")
                t = pd.read_csv(io.BytesIO(raw))
                rows += [(s.strip(), sec) for s in t["Symbol"]]
            except Exception as e:
                warn(f"  ! sector {sec}: {e}")
        # first listing wins (a stock in 'Bank' and 'Fin Services' stays 'Bank')
        pd.DataFrame(rows, columns=["symbol", "sector"]).drop_duplicates("symbol").to_csv(path, index=False)
    return apply_sector_overrides(pd.read_csv(path), path.with_name("sector_overrides.csv"))


def apply_sector_overrides(sec: pd.DataFrame, path: Path) -> pd.DataFrame:
    """Hand-checked corrections win over the 'first index list wins' rule that built sectors.csv."""
    sec = sec.copy()
    sec["symbol"] = sec["symbol"].astype(str).str.strip()
    sec["sector"] = sec["sector"].astype(str).str.strip()
    if Path(path).exists():
        ov = pd.read_csv(path, comment="#", skipinitialspace=True).dropna(subset=["symbol", "sector"])
        ov["symbol"], ov["sector"] = ov["symbol"].astype(str).str.strip(), ov["sector"].astype(str).str.strip()
        ov = ov.drop_duplicates("symbol", keep="last")
        sec = pd.concat([sec[~sec.symbol.isin(ov.symbol)], ov[["symbol", "sector"]]], ignore_index=True)
    return sec.drop_duplicates("symbol", keep="last").reset_index(drop=True)


def _norm_deals(t: pd.DataFrame, kind: str, fallback: date) -> pd.DataFrame:
    """Normalise NSE bulk/block csv (column names vary slightly) -> symbol,date,side,value_cr,client,kind."""
    t = t.copy()
    t.columns = [str(c).strip().upper() for c in t.columns]
    col = lambda *keys: next((c for c in t.columns if all(k in c for k in keys)), None)
    cs, cd, cb, cq, cp, cc = col("SYMBOL"), col("DATE"), col("BUY"), col("QUANTITY"), col("PRICE"), col("CLIENT")
    if not (cs and cb and cq and cp):
        return pd.DataFrame()
    dt = pd.to_datetime(t[cd], format="%d-%b-%Y", errors="coerce") if cd else pd.Series(pd.NaT, index=t.index)
    out = pd.DataFrame({
        "symbol": t[cs].astype(str).str.strip(),
        "date": dt.fillna(pd.Timestamp(fallback)),
        "side": t[cb].astype(str).str.strip().str.upper().str[0].map({"B": "BUY", "S": "SELL"}),
        "value_cr": pd.to_numeric(t[cq].astype(str).str.replace(",", ""), errors="coerce")
                    * pd.to_numeric(t[cp].astype(str).str.replace(",", ""), errors="coerce") / 1e7,
        "client": t[cc].astype(str).str.strip() if cc else "", "kind": kind,
    })
    return out.dropna(subset=["side", "value_cr"])


def update_deals(cache: Path, today: date) -> None:
    """NSE only serves the LATEST day's bulk/block file, so archive it daily -> data/deals/ builds real history."""
    d = cache / "deals"; d.mkdir(parents=True, exist_ok=True)
    for kind, url in (("BULK", BULK_URL), ("BLOCK", BLOCK_URL)):
        try:
            t = _norm_deals(pd.read_csv(io.BytesIO(http_get(url)), skipinitialspace=True), kind, today)
        except Exception as e:
            warn(f"  ! {kind} deals: {e}"); continue
        for day, g in t.groupby(t["date"].dt.date):
            g.to_csv(d / f"{day:%Y%m%d}_{kind}.csv", index=False)


def load_deals(cache: Path, asof: pd.Timestamp, lookback_days=7) -> pd.DataFrame:
    frames = []
    for f in sorted((cache / "deals").glob("*.csv")) if (cache / "deals").exists() else []:
        try:
            t = pd.read_csv(f, parse_dates=["date"])
        except Exception:
            continue
        frames.append(t)
    if not frames:
        return pd.DataFrame(columns=["symbol", "date", "side", "value_cr", "client", "kind"])
    t = pd.concat(frames).drop_duplicates()
    return t[(t.date <= asof) & (t.date > asof - pd.Timedelta(days=lookback_days))]


def deal_summary(deals: pd.DataFrame) -> pd.DataFrame:
    if deals is None or deals.empty:
        return pd.DataFrame(columns=["symbol", "deal_net_cr", "deal_buy_cr"]).set_index("symbol")
    sign = np.where(deals.side == "BUY", 1.0, -1.0)
    t = deals.assign(net=sign * deals.value_cr, buy=np.where(deals.side == "BUY", deals.value_cr, 0.0))
    g = t.groupby("symbol")
    return pd.DataFrame({"deal_net_cr": g.net.sum(), "deal_buy_cr": g.buy.sum()})


# ───────────────────────── indicators ─────────────────────────
def rsi(close: pd.Series, n=14) -> float:
    if len(close) < 3:
        return 50.0
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return float(100 - 100 / (1 + rs.iloc[-1])) if pd.notna(rs.iloc[-1]) else 50.0


def atr(g: pd.DataFrame, n=14) -> float:
    pc = g["close"].shift(1)
    tr = pd.concat([g["high"] - g["low"], (g["high"] - pc).abs(), (g["low"] - pc).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1 / n, adjust=False).mean().iloc[-1])


def clip01(x):
    return float(min(max(x, 0.0), 1.0))


def features(sym: str, g: pd.DataFrame):
    if len(g) < MIN_HISTORY:
        return None
    g = g.reset_index(drop=True)
    c, last = g["close"], g.iloc[-1]
    prev20 = g.iloc[-21:-1]
    ema = lambda n: float(c.ewm(span=n, adjust=False).mean().iloc[-1])
    e10, e20, e50 = ema(10), ema(20), ema(50)
    avg_qty = prev20["qty"].mean()
    avg_del = prev20["deliv_per"].mean()
    ats = g["qty"] / g["trades"].replace(0, np.nan)
    avg_ats = ats.iloc[-21:-1].mean()
    rng = last["high"] - last["low"]
    last10 = g.iloc[-10:]
    acc_mask = (last10["close"] > last10["prev_close"]) & (last10["qty"] > 1.2 * avg_qty) & \
               (last10["deliv_per"] > avg_del)
    turn5, turn20 = g["turnover_cr"].iloc[-5:].mean(), g["turnover_cr"].iloc[-25:-5].mean()
    a = atr(g)
    hi120, lo120 = float(g["high"].iloc[-120:].max()), float(g["low"].iloc[-120:].min())
    rsi_now, rsi_3 = rsi(c), rsi(c.iloc[:-3])
    f = dict(
        high120=hi120, low120=lo120,
        range_pos=float((last["close"] - lo120) / (hi120 - lo120)) if hi120 > lo120 else 0.5,
        drawdown=float(1 - last["close"] / hi120), rsi_chg3=rsi_now - rsi_3,
        ema5=float(c.ewm(span=5, adjust=False).mean().iloc[-1]),
        higher_low=bool(g["low"].iloc[-5:].min() >= g["low"].iloc[-15:-5].min()),
        above_prev5_high=bool(last["close"] > g["high"].iloc[-6:-1].max()),
        symbol=sym, close=float(last["close"]),
        ret1=float(last["close"] / last["prev_close"] - 1) if last["prev_close"] else 0.0,
        ret5=float(c.iloc[-1] / c.iloc[-6] - 1), ret21=float(c.iloc[-1] / c.iloc[-22] - 1),
        ema10=e10, ema20=e20, ema50=e50, rsi=rsi(c), atr=a, atr_pct=a / float(last["close"]),
        vol_ratio=float(last["qty"] / avg_qty) if avg_qty else 1.0,
        deliv_per=float(last["deliv_per"]) if pd.notna(last["deliv_per"]) else np.nan,
        deliv_ratio=float(last["deliv_per"] / avg_del) if avg_del and pd.notna(last["deliv_per"]) else 1.0,
        ats_ratio=float(ats.iloc[-1] / avg_ats) if pd.notna(avg_ats) and avg_ats else 1.0,
        turnover_cr=float(g["turnover_cr"].iloc[-20:].mean()),
        flow_ratio=float(turn5 / turn20) if turn20 else 1.0,
        high20=float(g["high"].iloc[-21:-1].max()), low10=float(g["low"].iloc[-10:].min()),
        close_loc=float((last["close"] - last["low"]) / rng) if rng > 0 else 0.5,
        dist_ema20=float(last["close"] / e20 - 1), acc_days10=int(acc_mask.sum()),
        above50=bool(last["close"] > e50), dist_ema50=float(last["close"] / e50 - 1),
    )
    f.update(quant_features(g))
    return f


def quant_features(g):
    """Factor inputs on split/bonus-adjusted returns. Anything without enough history stays NaN (scored as neutral)."""
    r = (g["close"] / g["prev_close"].replace(0, np.nan) - 1).fillna(0.0)
    level = (1 + r).cumprod()
    vol60 = float(r.iloc[-60:].std()) if len(r) >= 60 else np.nan
    ret = lambda n: float(level.iloc[-1] / level.iloc[-n - 1] - 1) if len(level) > n else np.nan
    risk_adj = lambda n: ret(n) / (vol60 * np.sqrt(n)) if vol60 and pd.notna(vol60) else np.nan
    last20 = level.iloc[-20:]
    five = g.iloc[-5:]
    up = five.loc[five.close > five.prev_close, "qty"].sum()
    down = five.loc[five.close < five.prev_close, "qty"].sum()
    gap = g["open"] / g["prev_close"].replace(0, np.nan) - 1
    return dict(vol60=vol60, mom1=risk_adj(21), mom3=risk_adj(63),
                maxdd20=float(-(last20 / last20.cummax() - 1).min()),
                updown5=float(min((up + 1) / (down + 1), 10)),
                gap_downs=int((gap.iloc[-60:] < -GAP_SIZE).sum()))


# ───────────────────────── scoring ─────────────────────────
def score(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["deliv_per"] = df["deliv_per"].fillna(df["deliv_per"].median())

    # WHALE: footprints of large, delivery-backed buying (+ real bulk/block-deal net buying when available)
    df["deal_net_cr"] = df.get("deal_net_cr", pd.Series(0.0, index=df.index)).fillna(0.0)
    df["deal_ratio"] = (df.deal_net_cr / df.turnover_cr.replace(0, np.nan)).fillna(0.0)
    w = (35 * df.vol_ratio.sub(1).div(2).clip(0, 1) + 25 * df.deliv_ratio.sub(1).div(.5).clip(0, 1)
         + 20 * df.ats_ratio.sub(1).clip(0, 1) + 10 * df.close_loc.clip(0, 1)
         + 10 * df.acc_days10.clip(upper=3) / 3
         + 15 * df.deal_ratio.div(.25).clip(0, 1))
    df["whale_score"] = (np.minimum(w, 100) * np.where(df.ret1 >= 0, 1.0, 0.5)).round(1)
    df["whale"] = (((df.whale_score >= 55) | ((df.deal_ratio >= .10) & (df.whale_score >= 40)))
                   & (df.deliv_per >= 40) & (df.turnover_cr >= 2) & (df.ret1 > -0.01))

    # HYPE: speculative frenzy -> big volume + big 5d move + thin delivery
    h = (40 * (df.vol_ratio / 4).clip(0, 1) + 30 * (df.ret5 / .15).clip(0, 1)
         + 30 * ((50 - df.deliv_per) / 30).clip(0, 1))
    df["hype_score"] = h.round(1)
    df["hype"] = (df.hype_score >= 55) & (df.deliv_per < 40)

    # TREND
    rsi_ok = np.where(df.rsi.between(50, 70), 1.0, np.where(df.rsi.between(45, 75), .5, 0.0))
    df["trend_score"] = (25 * (df.close > df.ema20) + 20 * (df.ema20 > df.ema50) + 15 * (df.ema10 > df.ema20)
                         + 20 * rsi_ok + 20 * (df.ret21 > 0)).round(0)

    # SAFETY: 6 binary checks
    checks = pd.DataFrame({
        "volatility_ok": df.atr_pct <= 0.04, "liquid": df.turnover_cr >= 5,
        "not_extended": df.dist_ema20 <= 0.10, "delivery_ok": df.deliv_per >= 35,
        "not_hype": ~df.hype, "no_circuit_spike": df.ret1 < 0.15,
    })
    df["safety_score"] = (checks.mean(axis=1) * 100).round(0)
    df["safety_flags"] = checks.apply(lambda r: [k for k, v in r.items() if not v], axis=1)

    # POTENTIAL / REVERSAL: stocks sitting LOW in their 6-month range that are starting to turn up with buyers showing up
    p = (25 * ((0.45 - df.range_pos) / 0.40).clip(0, 1)                 # cheap vs own 120-day range
         + 10 * ((df.drawdown - 0.10) / 0.25).clip(0, 1)                # has actually fallen from the high
         + 15 * (df.rsi_chg3 / 8).clip(0, 1) * df.rsi.between(30, 58)   # momentum turning up from weak zone
         + 10 * df.higher_low + 5 * df.above_prev5_high + 5 * (df.close > df.ema5)
         + 30 * (df.whale_score / 60).clip(0, 1))                       # buyers / delivery / bulk deals
    df["potential_score"] = p.round(1)
    df["is_potential"] = ((df.range_pos <= 0.40) & (df.drawdown >= 0.15) & df.rsi.between(30, 58) &
                          (df.rsi_chg3 > 0) & df.higher_low & (df.close > df.ema5) &
                          (df.whale | (df.vol_ratio >= 1.3) | (df.acc_days10 >= 2)) &
                          ~df.hype & (df.deliv_per >= 35) & (df.atr_pct <= 0.05) & (df.turnover_cr >= 3) &
                          (df.ret1 < 0.10) & (df.potential_score >= 45))
    # EARLY tier (relaxed) so the list is never empty: still low, base forming, buyers not yet confirmed
    loose = ((df.range_pos <= 0.50) & (df.drawdown >= 0.10) & df.rsi.between(28, 62) & (df.rsi_chg3 > -1) &
             (df.close > df.ema5 * 0.985) & ~df.hype & (df.deliv_per >= 30) & (df.atr_pct <= 0.06) &
             (df.turnover_cr >= 2) & (df.ret1 < 0.10) & (df.potential_score >= 25))
    df["potential_pool"] = df.is_potential | loose
    df["potential_tier"] = np.where(df.is_potential, "CONFIRMED", np.where(loose, "EARLY", ""))
    return df


def sector_table(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("sector")
    s = pd.DataFrame({
        "stocks": g.size(), "ret21": g.ret21.median(), "ret5": g.ret5.median(),
        "breadth50": g.above50.mean(), "flow": g.flow_ratio.median(),
        "whales": g.whale.sum(), "hype": g.hype.sum(), "deliv": g.deliv_per.median(),
    })
    s = s[s.stocks >= 3]
    pr = lambda x: x.rank(pct=True)
    s["score"] = (100 * (0.40 * pr(s.ret21) + 0.20 * pr(s.ret5) + 0.25 * pr(s.breadth50) + 0.15 * pr(s.flow))).round(0)

    def status(r):
        if r.score >= 65 and r.ret5 > 0: return "LEADING"
        if r.ret5 > 0 and r.score < 65 and r.ret5 > s.ret5.median(): return "IMPROVING"
        if r.score >= 50 and r.ret5 <= 0: return "WEAKENING"
        return "LAGGING"
    s["status"] = s.apply(status, axis=1)
    return s.sort_values("score", ascending=False)


def add_alpha(df, secs):
    """Cross-sectional factor percentiles (0-100) and the weighted composite."""
    rank = lambda s: (s.replace([np.inf, -np.inf], np.nan).rank(pct=True) * 100).fillna(50.0)
    z = lambda s: ((s - s.mean()) / (s.std() or 1.0)).clip(-3, 3).fillna(0.0)
    df["f_mom"] = pd.concat([rank(df.mom1), rank(df.mom3), rank(df.dist_ema20), rank(df.dist_ema50)], axis=1).mean(axis=1)
    logz = lambda s: z(np.log(s.where(s > 0)))
    df["f_flow"] = rank(logz(df.vol_ratio) + logz(df.deliv_ratio) + logz(df.updown5))
    df["f_qual"] = (rank(-df.vol60) + rank(-df.maxdd20)) / 2
    tail = secs.score.rank(pct=True) * 100 + secs.status.map({"LEADING": 10, "LAGGING": -10}).fillna(0)
    df["f_sec"] = df.sector.map(tail.clip(0, 100)).fillna(50.0)
    df["alpha"] = 0.30 * df.f_mom + 0.30 * df.f_flow + 0.20 * df.f_qual + 0.20 * df.f_sec
    for c in ("f_mom", "f_flow", "f_qual", "f_sec", "alpha"):
        df[c] = df[c].round(0)
    df["adtv_cr"] = df.turnover_cr.round(2)
    df["thin"] = df.turnover_cr < MIN_ADTV_CR
    df["gap_risk"] = df.gap_downs >= GAP_LIMIT
    df["tradable"] = ~df.thin & ~df.gap_risk
    df["exec_risk"] = np.select([df.thin, df.gap_risk, df.turnover_cr < 25],
                                ["Thin Liquidity — Avoid", "Gap Risk", "Medium"], "Low")
    return df


def level_of(g):
    return (g.close / g.prev_close.replace(0, np.nan)).fillna(1.0).cumprod()


def market_regime(hist, breadth):
    """Four votes (breadth, advance/decline, trend, volatility) -> RISK_ON / SELECTIVE / RISK_OFF.
    Breadth below 40% is always RISK_OFF. `hist` must end on the day being judged."""
    days = hist.assign(up=hist.close > hist.prev_close, dn=hist.close < hist.prev_close).groupby("date")[["up", "dn"]].sum()
    ad = (days.up / days.dn.clip(lower=1)).iloc[-5:].mean()
    nifty = hist[hist.symbol == "NIFTYBEES"].sort_values("date")
    if len(nifty) >= 60:
        level, name = level_of(nifty).reset_index(drop=True), "NIFTYBEES"
    else:
        r = (hist.close / hist.prev_close.replace(0, np.nan) - 1).groupby(hist.date).median().fillna(0.0)
        level, name = (1 + r).cumprod().reset_index(drop=True), "median stock"
    above = lambda n: bool(level.iloc[-1] > level.ewm(span=n, adjust=False).mean().iloc[-1]) if len(level) >= n else None
    e50, e200 = above(50), above(200)
    seen = [x for x in (e50, e200) if x is not None]
    trend = 1 if seen and all(seen) else -1 if seen and not any(seen) else 0
    ret = level.pct_change().dropna()
    base = ret.iloc[-120:].std()
    vol = float(ret.iloc[-20:].std() / base) if len(ret) >= 60 and base else None
    votes = dict(breadth=1 if breadth > 60 else -1 if breadth < 40 else 0,
                 thrust=1 if ad > 1.2 else -1 if ad < 0.8 else 0,
                 trend=trend, volatility=-1 if vol is not None and vol > 1.25 else 0)
    total = sum(votes.values())
    if breadth < 40 or total <= -2:
        regime, mult = "RISK_OFF", 0.0
    elif total >= 2 and votes["volatility"] == 0:
        regime, mult = "RISK_ON", 1.0
    else:
        regime, mult = "SELECTIVE", 0.5
    return dict(regime=regime, size_mult=mult, score=total, votes=votes, breadth=round(breadth, 1),
                ad5=round(float(ad), 2), trend_on=name, above_ema50=e50, above_ema200=e200,
                vol_ratio=None if vol is None else round(vol, 2))


def position_qty(entry, stop, account, max_risk_pct, size_mult=1.0):
    """Shares limited by BOTH rupee risk and a 30%-of-account cap per stock."""
    risk = entry - stop
    if risk <= 0 or entry <= 0:
        return 0
    return int(min(account * max_risk_pct / 100 * size_mult / risk, account * MAX_POSITION / entry))


def trade_plan(r, account, max_risk_pct, size_mult=1.0):
    entry = r.close
    stop = max(entry - 1.5 * r.atr, r.low10 * 0.995)
    if stop >= entry - 0.5 * r.atr:
        stop = entry - 1.5 * r.atr
    risk = entry - stop
    qty = position_qty(round(entry, 2), round(stop, 2), account, max_risk_pct, size_mult)
    qty = min(qty, int(r.turnover_cr * 1e7 * MAX_ADTV_SHARE / entry))
    return dict(entry=round(entry, 2), stop=round(stop, 2),
                t1=round(entry + 1.5 * risk, 2), t2=round(entry + 2.5 * risk, 2),
                t3=round(entry + 4.0 * risk, 2), risk_pct=round(100 * risk / entry, 2),
                rr_t2=2.5, qty=qty, capital_used=round(qty * entry))


# ───────────────────────── analysis pipeline ─────────────────────────
def build(hist, sec, args, deals=None):
    """Run the full scoring stack on `hist` (as of its last date). Used for the live run AND every backtest day."""
    feats = [f for s_, g in hist.groupby("symbol") if (f := features(s_, g))]
    df = pd.DataFrame(feats)
    df = df.merge(sec, on="symbol", how="left")
    df["sector"] = df["sector"].fillna("Other")
    df = df[(df.close >= args.min_price) & (df.turnover_cr >= args.min_turnover_cr)].reset_index(drop=True)
    ds = deal_summary(deals)
    df = df.merge(ds, left_on="symbol", right_index=True, how="left")
    df = score(df)

    secs = sector_table(df[df.sector != "Other"])
    df = df.merge(secs[["score", "status"]].rename(columns={"score": "sector_score", "status": "sector_status"}),
                  left_on="sector", right_index=True, how="left")
    df["sector_score"] = df.sector_score.fillna(0)
    df = add_alpha(df, secs)
    top_sectors = list(secs.head(5).index)
    df["in_top_sector"] = df.sector.isin(top_sectors)
    df["composite"] = (0.35 * df.trend_score + 0.25 * df.whale_score + 0.20 * df.safety_score
                       + 0.20 * df.sector_score).round(1)
    df["is_safe"] = (df.trend_score >= 75) & (df.safety_score == 100) & df.in_top_sector
    df["is_swing"] = ((df.trend_score >= 60) & (df.rsi < 75) & (df.close >= 0.98 * df.high20) &
                      (df.whale | (df.vol_ratio >= 1.5)) & ~df.hype & (df.safety_score >= 66))
    df["pick_type"] = ""
    df["rank_in_sector"] = 0
    return df, secs, top_sectors


def kind_of(r):
    if r.get("is_potential", False) and not (r.is_swing or r.is_safe):
        return "REVERSAL"
    return "SWING" if r.is_swing else "SAFE" if r.is_safe else "TREND"


def pick_sector_leaders(df, top_sectors):
    """Best stock of each top-5 sector (swing > safe > best trend)."""
    picks = []
    for sec_name in top_sectors:
        d = df[df.sector == sec_name]
        for m in (d.is_swing, d.is_safe, (d.trend_score >= 60) & ~d.hype):
            c = d[m & d.tradable].sort_values("alpha", ascending=False)
            if len(c):
                picks.append(c.index[0]); break
    return picks


def pick_overall_v1(df, n=5, per_sector=2):
    """Top-N across the whole market. Swing/safe setups get a ranking bonus; max `per_sector` per sector."""
    pool = df[(~df.hype) & (df.trend_score >= 60) & (df.safety_score >= 66)].copy()
    pool["_rank"] = pool.composite + 8 * pool.is_swing + 4 * pool.is_safe
    picks, cnt = [], {}
    for idx, r in pool.sort_values("_rank", ascending=False).iterrows():
        if cnt.get(r.sector, 0) >= per_sector and r.sector != "Other":
            continue
        picks.append(idx); cnt[r.sector] = cnt.get(r.sector, 0) + 1
        if len(picks) == n: break
    return picks


def breadth_of(df):
    """Breadth of the supplied (usually screened) dataframe; useful for legacy comparisons."""
    return float(df.above50.mean()) * 100


def market_breadth_of(hist):
    """Market-wide % above EMA50, calculated before price/liquidity screening.

    Only symbols with at least MIN_HISTORY observations and a bar on the
    requested as-of date are included. This prevents today's filtered scanner
    universe from biasing the market-regime vote.
    """
    if hist.empty:
        return 0.0
    asof = hist["date"].max()
    above = []
    for _, g in hist.groupby("symbol", sort=False):
        g = g.sort_values("date")
        if len(g) < MIN_HISTORY or g["date"].iloc[-1] != asof:
            continue
        close = g["close"].astype(float)
        ema50 = close.ewm(span=50, adjust=False).mean().iloc[-1]
        if pd.notna(ema50) and ema50 > 0:
            above.append(bool(close.iloc[-1] > ema50))
    return float(np.mean(above) * 100) if above else 0.0


def regime_of(breadth):
    return "BULLISH" if breadth >= 55 else "CHOPPY" if breadth >= 40 else "RISK_OFF"


def pick_overall_v2(df, n=5, per_sector=2):
    """v2 (previous rules, kept for comparison): regime-gated. SWING first; SAFE only in LEADING sectors with whale >= 65; no picks when breadth < 40%."""
    breadth = breadth_of(df)
    regime = regime_of(breadth)
    if regime == "RISK_OFF":
        return []
    pool = df[(~df.hype) & (df.trend_score >= 60) & (df.safety_score >= 66)]
    leading = pool.sector_status == "LEADING"
    if regime == "CHOPPY":
        pool = pool[leading & pool.is_swing & (pool.whale_score >= 60)]
    else:
        pool = pool[pool.is_swing | (pool.is_safe & leading & (pool.whale_score >= 65))]
        if breadth <= 60:                      # above 60% breadth the sector-status gate is lifted
            pool = pool[pool.sector_status.isin(["LEADING", "IMPROVING"])]
    picks, cnt = [], {}
    for idx, r in pool.sort_values(["is_swing", "composite"], ascending=False).iterrows():
        if cnt.get(r.sector, 0) >= per_sector:
            continue
        picks.append(idx); cnt[r.sector] = cnt.get(r.sector, 0) + 1
        if len(picks) == n: break
    return picks


def pick_overall(df, regime, n=5, per_sector=2):
    """v3: tradable names only, ranked by alpha; nothing in RISK_OFF, only LEADING sectors in SELECTIVE."""
    if regime == "RISK_OFF":
        return []
    pool = df[(~df.hype) & df.tradable & (df.trend_score >= 60) & (df.safety_score >= 66)]
    leading = pool.sector_status == "LEADING"
    if regime == "SELECTIVE":
        pool = pool[leading & ((pool.is_swing & (pool.whale_score >= 60)) | (pool.is_safe & (pool.whale_score >= 65)))]
    else:
        pool = pool[pool.is_swing | (pool.is_safe & leading & (pool.whale_score >= 65))]
        if breadth_of(df) <= 60:
            pool = pool[pool.sector_status.isin(["LEADING", "IMPROVING"])]
    picks, cnt = [], {}
    for idx, r in pool.sort_values(["is_swing", "alpha"], ascending=False).iterrows():
        if cnt.get(r.sector, 0) >= per_sector:
            continue
        picks.append(idx); cnt[r.sector] = cnt.get(r.sector, 0) + 1
        if len(picks) == n: break
    return picks


def pick_potential(df, regime=None, n=5, per_sector=2):
    pool = df[df.potential_pool & df.tradable]
    if regime == "SELECTIVE":
        pool = pool[pool.is_potential]
    pool = pool.assign(_k=lambda x: x.potential_score + 100 * x.is_potential)
    pool = pool.sort_values("_k", ascending=False)
    picks, cnt = [], {}
    for idx, r in pool.iterrows():
        if cnt.get(r.sector, 0) >= per_sector and r.sector != "Other":
            continue
        picks.append(idx); cnt[r.sector] = cnt.get(r.sector, 0) + 1
        if len(picks) == n: break
    return picks


# ───────────────────────── backtest (walk-forward on cached history) ─────────────────────────
def simulate(arr, d, plan, hold, slip):
    """Enter next session's open; exit at stop / T2 / time-stop. Stop is checked first (conservative).
    Gross = raw open fill, no costs. Net = open fill worsened by `slip`, minus round-trip COST."""
    dates, o, h, l, c = arr
    i = int(dates.searchsorted(np.datetime64(d), side="right"))
    if i + hold > len(dates):
        return None
    entry, stop, t1, t2 = o[i], plan["stop"], plan["t1"], plan["t2"]
    risk = plan["entry"] - plan["stop"]
    if risk <= 0 or entry <= stop:
        gross = entry / plan["entry"] - 1
        net, base_risk = gross - slip - COST, max(risk, 1e-9)
        return dict(ret_gross=gross, ret=net, r=net * plan["entry"] / base_risk, why="gap_stop", t1=False)
    hit1 = False
    for k in range(i, i + hold):
        if l[k] <= stop:
            px, why = min(o[k], stop), "stop"; break
        if h[k] >= t1: hit1 = True
        if h[k] >= t2:
            px, why = max(o[k], t2), "target"; break
    else:
        px, why = c[i + hold - 1], "time"
    fill = entry * (1 + slip)
    net = px / fill - 1 - COST
    return dict(ret_gross=px / entry - 1, ret=net, r=net * fill / risk, why=why, t1=hit1)


def max_drawdown(x, hold, step):
    """Closed-trade equity curve. Capital is split into overlapping cohorts of 5 slots; unused slots stay in cash."""
    cohorts = max(1, -(-hold // step))
    eq = (1 + (x.ret * x.w).groupby(x.date).sum().sort_index() / 5 / cohorts).cumprod()
    return float((eq / np.maximum(eq.cummax(), 1) - 1).min())


# ───────── backtest cache: a past day's picks never need scoring twice ─────────
ROW_KEYS = ("symbol", "sector", "close", "atr", "low10", "turnover_cr", "is_potential", "is_swing", "is_safe")


def score_day(hist, sec, args, d):
    """Everything the backtest needs from one past date, using only data up to that date."""
    asof_hist = hist[hist.date <= d]
    df, secs, tops = build(asof_hist, sec, args, deals=None)
    if df.empty:
        return dict(syms=[], books=[])
    # Keep v2's historical screened-universe breadth for a like-for-like
    # comparison; v3 regime uses market-wide breadth before screening.
    old = regime_of(breadth_of(df))
    now = market_regime(asof_hist, market_breadth_of(asof_hist))
    pots = pick_potential(df, now["regime"]) if now["size_mult"] else []
    books = [("v1", pick_overall_v1(df), 1.0),
             ("v2", pick_overall_v2(df), 0.5 if old == "CHOPPY" else 1.0),
             ("overall", pick_overall(df, now["regime"]), now["size_mult"]),
             ("sector_leaders", pick_sector_leaders(df, tops), 1.0),
             ("potential", pots, 1.0)]
    plain = lambda v: v.item() if hasattr(v, "item") else v
    return dict(syms=list(df.symbol.head(400)),
                books=[(n, [{k: plain(df.at[i, k]) for k in ROW_KEYS} for i in idxs], w) for n, idxs, w in books])


def open_bt_cache(sec, args):
    """SQLite file inside the data/ folder. A change to this code, the sector list or the filters starts it afresh."""
    Path(args.cache).mkdir(parents=True, exist_ok=True)
    rules = hashlib.sha256(Path(__file__).read_bytes() + sec.to_csv(index=False).encode()
                           + f"{args.min_price}|{args.min_turnover_cr}".encode()).hexdigest()
    db = sqlite3.connect(Path(args.cache) / "backtest.db")
    db.execute("CREATE TABLE IF NOT EXISTS days (date TEXT PRIMARY KEY, stamp TEXT, result TEXT)")
    return db, rules


def backtest(hist, sec, args):
    arrs = {s_: (g["date"].values, g["open"].values, g["high"].values, g["low"].values, g["close"].values)
            for s_, g in hist.groupby("symbol")}
    dates = np.sort(hist["date"].unique())
    hold = args.hold
    if len(dates) < MIN_HISTORY + hold + 5:
        return None
    cand = dates[max(MIN_HISTORY, len(dates) - hold - args.bt_days):len(dates) - hold:args.bt_step]
    trades, base, scored = [], [], 0
    db, rules = open_bt_cache(sec, args)
    daily = hist.groupby("date").close.agg(["size", "sum"]).round(2)   # notices late or corrected price files
    for d in cand:
        d = pd.Timestamp(d)
        key = f"{d:%Y-%m-%d}"
        stamp = hashlib.sha256((rules + daily[daily.index <= d].tail(60).to_csv()).encode()).hexdigest()
        row = db.execute("SELECT result FROM days WHERE date = ? AND stamp = ?", (key, stamp)).fetchone()
        if row:
            day = json.loads(row[0])
        else:
            try:
                day = score_day(hist, sec, args, d)
            except Exception as e:
                warn(f"  ! backtest {d:%F}: {e}"); continue
            scored += 1
            db.execute("INSERT OR REPLACE INTO days VALUES (?, ?, ?)", (key, stamp, json.dumps(day)))
            db.commit()
        if not day["syms"]: continue
        rets = []
        for x in day["syms"]:                                # baseline: same entry/exit timing, every liquid stock
            dts, o_, _, _, c_ = arrs[x]
            i = int(dts.searchsorted(d.to_datetime64(), side="right"))
            if i + hold <= len(dts):
                rets.append(c_[i + hold - 1] / o_[i] - 1)
        if rets:
            base.append(float(np.mean(rets)))
        books = []
        for name, rows, w in day["books"]:
            if name == "potential":
                books += [(f"potential_{h}", rows, h, w) for h in (hold, *POT_HOLDS)]
            else:
                books.append((name, rows, hold, w))
        for book, rows, h, w in books:
            for r in map(pd.Series, rows):
                arr = arrs[r.symbol]
                if book.startswith("potential"):          # same entries for 10/20/30, so horizons compare fairly
                    i = int(arr[0].searchsorted(d.to_datetime64(), side="right"))
                    if i + max(POT_HOLDS) > len(arr[0]):
                        continue
                res = simulate(arr, d.to_datetime64(), trade_plan(r, args.account, args.max_risk_pct), h,
                               args.slippage_pct / 100)
                if res: trades.append(dict(book=book, date=f"{d:%Y-%m-%d}", symbol=r.symbol, sector=r.sector,
                                           type=kind_of(r), w=w, hold=h, **res))
    db.close()
    print(f"Backtest cache: {len(cand) - scored} days reused, {scored} scored now")
    if not trades:
        return None
    t = pd.DataFrame(trades)

    def stats(x):
        if not len(x):
            return None
        gain, loss = float(x.ret[x.ret > 0].sum()), float(-x.ret[x.ret < 0].sum())
        return dict(trades=int(len(x)), days=int(x.date.nunique()), win_rate=round(float((x.ret > 0).mean()), 3),
                    gross_ret=round(float(x.ret_gross.mean()), 4), avg_ret=round(float(x.ret.mean()), 4),
                    avg_r=round(float(x.r.mean()), 2), profit_factor=round(gain / loss, 2) if loss else None,
                    max_dd=round(max_drawdown(x, int(x.hold.iloc[0]), args.bt_step), 4),
                    t1_hit=round(float(x.t1.mean()), 3),
                    stopped=round(float(x.why.isin(["stop", "gap_stop"]).mean()), 3),
                    target=round(float((x.why == "target").mean()), 3))
    book = lambda name: stats(t[t.book == name])
    ov = t[t.book == "overall"]
    v2 = t[t.book == "v2"]
    # rolling check: the most recent 30 simulated signals of each bucket
    rolling = {name: stats(x.sort_values("date").tail(30)) for name, x in (
        ("Top 5 overall (v3)", ov), ("v2 SWING", v2[v2.type == "SWING"]),
        ("Sector leaders", t[t.book == "sector_leaders"]), ("Potential", t[t.book == f"potential_{hold}"]))}
    uni = float(np.mean(base)) if base else None
    slip = args.slippage_pct / 100
    return dict(
        hold_days=hold, signal_days=len(cand), first=f"{pd.Timestamp(cand[0]):%Y-%m-%d}",
        last=f"{pd.Timestamp(cand[-1]):%Y-%m-%d}", cost_pct=COST * 100, slippage_pct=args.slippage_pct,
        universe_avg_ret=round(uni, 4) if uni is not None else None,
        universe_net_ret=round((1 + uni) / (1 + slip) - 1 - COST, 4) if uni is not None else None,
        overall_v1=book("v1"), overall_v2=book("v2"), overall=book("overall"), sector_leaders=book("sector_leaders"), rolling=rolling,
        potential={str(h): book(f"potential_{h}") for h in (hold, *POT_HOLDS)},
        by_type={k: stats(g) for k, g in ov.groupby("type")},
        recent=json.loads(ov.sort_values("date").tail(25).round(4).to_json(orient="records")),
        note="Walk-forward on cached bhavcopy: each past day re-scored using only data up to that day; entry = next open; "
             "exit at stop, T2 (2.5R) or after hold days. Bulk/block deals are not in the backtest (no history). "
             "All rule versions were designed with this window known, so treat every result as in-sample. "
             "Past results do not guarantee future results.")


# ───────────────────────── main ─────────────────────────
def past_odds(g):
    """How often this stock was higher N sessions later: all past days, and days on the same side of its 50-EMA as today."""
    level = (g.close / g.prev_close.replace(0, np.nan)).fillna(1.0).cumprod().reset_index(drop=True)
    if len(level) < MIN_HISTORY + 5:
        return None
    above = level > level.ewm(span=50, adjust=False).mean()
    out = {}
    for n in (5, 20, 60):
        fwd = level.shift(-n) / level - 1
        sets = {"all": fwd.iloc[MIN_HISTORY:], "like": fwd.iloc[MIN_HISTORY:][above.iloc[MIN_HISTORY:] == above.iloc[-1]]}
        out[str(n)] = {k: [int(v.count()), round(float((v.dropna() > 0).mean()), 3), round(float(v.median()), 4),
                           round(float(v.quantile(0.1)), 4)] if v.count() else None for k, v in sets.items()}
    return out


def live_record(hdir, hist, args):
    """Outcome of picks that were really published (public/history), once their holding period has finished."""
    res, seen = [], set()
    groups = {s_: g for s_, g in hist.groupby("symbol")}
    for f in sorted(hdir.glob("*.json")):
        try:
            h = json.loads(f.read_text())
            d = np.datetime64(h["meta"]["asof"])
            if h["meta"].get("demo") != bool(args.demo):
                continue
            for p in h.get("top5_overall") or []:
                g = groups.get(p["symbol"])
                if g is None or (p["symbol"], str(d)) in seen:
                    continue
                seen.add((p["symbol"], str(d)))
                out = simulate((g["date"].values, g["open"].values, g["high"].values, g["low"].values, g["close"].values),
                               d, p, args.hold, args.slippage_pct / 100)
                if out:
                    res.append(out["ret"])
        except Exception as e:
            warn(f"  ! history {f.name}: {e}")
    res = res[-30:]
    if not res:
        return dict(trades=0)
    gain, loss = sum(x for x in res if x > 0), -sum(x for x in res if x < 0)
    return dict(trades=len(res), win_rate=round(sum(x > 0 for x in res) / len(res), 3),
                avg_ret=round(float(np.mean(res)), 4), profit_factor=round(gain / loss, 2) if loss else None)


def export_winners(hist, sec_map, out):
    """One-year file for the portfolio page: 252 adjusted daily returns plus latest indicators."""
    dates = sorted(hist.date.unique())[-252:]
    stocks = {}
    for sym, g in hist.groupby("symbol"):
        g = g.sort_values("date")
        if len(g) < 200 or g.date.iloc[-1] != dates[-1]:
            continue
        ratio = (g.close / g.prev_close.replace(0, np.nan)).fillna(1.0)
        level = ratio.cumprod()
        adj = level * g.close.iloc[-1] / level.iloc[-1]          # split/bonus adjusted close
        f = adj / g.close
        hi, lo, pc = g.high * f, g.low * f, adj.shift()
        tr = pd.concat([hi - lo, (hi - pc).abs(), (lo - pc).abs()], axis=1).max(axis=1)
        turnover = float((g.close * g.qty).tail(20).mean() / 1e7)
        base_q, base_d = g.qty.iloc[-80:-20].mean(), g.deliv_per.iloc[-80:-20].mean()
        if sym != "NIFTYBEES" and turnover < MIN_ADTV_CR:
            continue
        num = lambda x: round(float(x), 2) if np.isfinite(x) else None
        ema = lambda n: num(adj.ewm(span=n, adjust=False).mean().iloc[-1])
        r = pd.Series(((ratio - 1) * 10000).values, index=g.date).reindex(dates)
        stocks[sym] = dict(
            sector=str(sec_map.get(sym, "Unknown")), close=num(adj.iloc[-1]), ema10=ema(10), ema20=ema(20), ema200=ema(200),
            rsi=num(rsi(adj)), atr=num(tr.ewm(alpha=1 / 14, adjust=False).mean().iloc[-1]), low20=num(lo.tail(20).min()),
            volx=num(g.qty.tail(20).mean() / base_q), delx=num(g.deliv_per.tail(20).mean() / base_d),
            r=[int(round(x)) if np.isfinite(x) else None for x in r])
    data = dict(asof=f"{pd.Timestamp(dates[-1]):%Y-%m-%d}", dates=[f"{pd.Timestamp(d):%Y-%m-%d}" for d in dates], stocks=stocks)
    (out / "winners.json").write_text(json.dumps(data, separators=(",", ":")))


def publish_v3_scan(full_hist: pd.DataFrame, sec: pd.DataFrame, out: Path, account: float, asof: pd.Timestamp, demo: bool = False) -> None:
    """Publish independent V3 results after the main NSE scanner has loaded its cache."""
    target = out / "data" / "v3_dashboard.json"
    if demo:
        print("V3 skipped for demo data; no synthetic V3 signals are published.")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        import v3_engine

        sectors = dict(zip(sec["symbol"].astype(str), sec["sector"].astype(str)))
        fundamentals_path = target.parent / "fundamentals.json"
        fundamentals = json.loads(fundamentals_path.read_text()) if fundamentals_path.exists() else {}
        result = v3_engine.analyze(full_hist, sectors, fundamentals, capital=account, asof=asof)
        target.write_text(json.dumps(result, allow_nan=False, separators=(",", ":")))
        print(f"V3 {result['asof']}: {result['regime']['classification']}; "
              f"{len(result['candidates'])} eligible candidates -> {target}")
    except Exception as exc:
        target.unlink(missing_ok=True)
        print(f"V3 scan not published (main V1/V2 scan remains successful): {exc}", file=sys.stderr)


def run(args):
    year = None
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    if args.demo:
        import demo_data
        cache = demo_data.make(Path(args.cache) / "demo")
        sec_path = cache / "sectors.csv"
        hist = load_history(cache, demo_data.LAST_DAY, polite_sleep=0, offline=True)
        asof_ts = hist["date"].max()
        deals = _norm_deals(pd.read_csv(cache / "deals.csv"), "BULK", asof_ts.date())
    else:
        end = datetime.now(IST).date()          # today in IST; a 404 for today just means "not published yet"
        cache = Path(args.cache)
        year = load_history(cache, end, calendar_days=420)
        hist = year[year.date >= pd.Timestamp(end) - pd.Timedelta(days=330)]   # other outputs keep their old window
        sec_path = Path(args.sectors)
        asof_ts = hist["date"].max()
        if not args.no_deals:
            update_deals(cache, asof_ts.date())
        deals = load_deals(cache, asof_ts)

    asof = asof_ts
    print(f"Loaded {hist.symbol.nunique()} symbols, {hist.date.nunique()} sessions, as of {asof:%d-%b-%Y}")
    sec = load_sectors(sec_path)

    # shrink to liquid names once (keeps backtest fast)
    last = hist[hist.date > asof - pd.Timedelta(days=30)].groupby("symbol").agg(t=("turnover_cr", "mean"), p=("close", "last"))
    keep = last[(last.t >= args.min_turnover_cr) & (last.p >= args.min_price)].index
    full_hist = hist          # backtest filters liquidity day by day, never by today's survivors
    hist = hist[hist.symbol.isin(keep)]

    df, secs, top_sectors = build(hist, sec, args, deals)
    # Regime breadth must represent the market, not only stocks surviving
    # this scanner's price and turnover filters.
    breadth = market_breadth_of(full_hist)
    macro = market_regime(full_hist, breadth)
    regime, size_mult = macro["regime"], macro["size_mult"]
    # beta to the market over the last 120 sessions, for the low-beta watchlist
    rets = hist.assign(r=hist.close / hist.prev_close.replace(0, np.nan) - 1).pivot_table(index="date", columns="symbol", values="r").tail(120)
    mkt_r = rets["NIFTYBEES"] if "NIFTYBEES" in rets and rets["NIFTYBEES"].count() >= 60 else rets.median(axis=1)
    beta = {s_: rets[s_].cov(mkt_r) / mkt_r[rets[s_].notna()].var() for s_ in rets.columns if rets[s_].count() >= 60}
    df["beta"] = df.symbol.map(beta).round(2)
    plans = df.apply(lambda r: trade_plan(r, args.account, args.max_risk_pct, size_mult), axis=1, result_type="expand")
    df = pd.concat([df, plans], axis=1)

    cols = ["symbol", "sector", "sector_status", "close", "ret1", "ret5", "ret21", "rsi", "atr_pct",
            "vol_ratio", "deliv_per", "deliv_ratio", "ats_ratio", "acc_days10", "turnover_cr", "deal_net_cr",
            "whale_score", "hype_score", "potential_score", "is_potential", "potential_tier", "range_pos", "drawdown", "rsi_chg3", "trend_score", "safety_score", "safety_flags", "composite",
            "whale", "hype", "is_safe", "is_swing", "entry", "stop", "t1", "t2", "t3", "risk_pct", "qty",
            "capital_used", "pick_type", "rank_in_sector", "alpha", "f_mom", "f_flow", "f_qual", "f_sec", "adtv_cr",
            "gap_downs", "exec_risk", "beta"]
    rec = lambda d: json.loads(d[cols].round(4).to_json(orient="records"))
    top = lambda m, by, n: rec(df[m].sort_values(by, ascending=False).head(n))

    sector_picks = pick_sector_leaders(df, top_sectors)
    overall_picks = pick_overall(df, regime)
    for i in set(sector_picks) | set(overall_picks):
        df.loc[i, "pick_type"] = kind_of(df.loc[i])
    pot_picks = pick_potential(df, regime)
    for i in pot_picks:
        if not df.loc[i, "pick_type"]:          # keep SWING/SAFE label on Top 5 picks
            df.loc[i, "pick_type"] = "REVERSAL"
    pot_rows = []
    for sec_name in df.sector.unique():
        d = df[(df.sector == sec_name) & df.potential_pool].assign(_k=lambda x: x.potential_score + 100 * x.is_potential)
        d = d.sort_values("_k", ascending=False).head(5)
        for k, idx in enumerate(d.index, 1):
            pot_rows.append(idx); df.loc[idx, "rank_in_sector"] = k
    potential_top5 = rec(df.loc[pot_picks]) if pot_picks else []
    potential_by_sector = rec(df.loc[pot_rows].sort_values(["sector", "rank_in_sector"])) if pot_rows else []
    top5 = rec(df.loc[sector_picks]) if sector_picks else []
    top5_overall = rec(df.loc[overall_picks]) if overall_picks else []

    rows = []
    for sec_name in secs.index:
        d = df[(df.sector == sec_name) & (df.trend_score >= 50) & ~df.hype].sort_values("composite", ascending=False).head(5)
        for i, idx in enumerate(d.index, 1):
            rows.append(idx); df.loc[idx, "rank_in_sector"] = i
            if not df.loc[idx, "pick_type"]: df.loc[idx, "pick_type"] = kind_of(df.loc[idx])
    by_sector = rec(df.loc[rows]) if rows else []

    prev, run_log, old = None, [], {}
    try:
        old = json.loads((out / 'latest.json').read_text())['meta']
        prev, run_log = old['asof'], old.get('run_log', [])
    except Exception: pass
    # signal churn: today's top 10 by alpha + swing setups, against the previous session's list
    top10 = df[~df.hype & df.tradable].sort_values("alpha", ascending=False).head(10)
    signals = sorted(set(top10.symbol) | set(df[df.is_swing & df.tradable].symbol))
    before = old.get("signals") if prev != f"{asof:%Y-%m-%d}" else old.get("prev_signals")
    churn = None
    if before and signals and old.get("demo") == bool(args.demo):
        kept = len(set(signals) & set(before))
        churn = dict(pct=round(100 * (1 - kept / len(signals))), kept=kept, total=len(signals))
    now = datetime.now(IST)
    today_status = None
    if not args.demo:
        if asof.date() == now.date():
            today_status = "published"
        elif now.weekday() >= 5:
            today_status = "no_session"
        elif any(str(now.date()) in w for w in WARN):
            today_status = "download_failed"
        else:
            today_status = "not_published"      # NSE 404: not uploaded yet, or market holiday
        run_log = ([dict(time=f"{now:%Y-%m-%d %H:%M}", status=today_status, asof=f"{asof:%Y-%m-%d}")] + run_log)[:20]
    bt = None if args.no_backtest else backtest(full_hist, sec, args)

    mkt = dict(
        run_date=f"{now:%Y-%m-%d}", today_status=today_status, run_log=run_log,
        asof=f"{asof:%Y-%m-%d}", generated=datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"),
        universe=int(len(df)), advancers=int((df.ret1 > 0).sum()), decliners=int((df.ret1 < 0).sum()),
        pct_above_ema50=round(breadth, 1), top_sectors=top_sectors,
        demo=bool(args.demo), account=args.account, max_risk_pct=args.max_risk_pct, regime=regime,
        size_mult=size_mult, macro=macro, signals=signals, prev_signals=before, churn=churn,
        deals_used=int(len(deals)) if deals is not None else 0,
        sessions=int(hist.date.nunique()), new_session=(prev != f"{asof:%Y-%m-%d}"), warnings=WARN[:8],
    )
    live = live_record(out / "history", full_hist, args)
    payload = dict(
        live=live,
        meta=mkt,
        sectors=json.loads(secs.reset_index().round(4).to_json(orient="records")),
        top5_overall=top5_overall, top5=top5, by_sector=by_sector,
        potential_top5=potential_top5, potential=rec(df[df.potential_pool].assign(_k=lambda x: x.potential_score + 100 * x.is_potential).sort_values("_k", ascending=False).head(40)),
        potential_by_sector=potential_by_sector,
        whales=top(df.whale, "whale_score", 25),
        hype=top(df.hype, "hype_score", 20),
        safe=top(df.is_safe, "composite", 25),
        swing=top(df.is_swing, "composite", 25),
        leaders=rec(df.sort_values("composite", ascending=False).head(60)),
        low_beta=rec(df[(df.beta <= 0.8) & ~df.hype & df.tradable & df.above50].sort_values("alpha", ascending=False).head(25)),
        backtest=bt,
    )
    (out / "latest.json").write_text(json.dumps(payload, indent=1))
    # market data for every scored stock, so the dashboard can match any holding in the browser (holdings never reach the repo)
    q = df[["symbol", "sector", "sector_status", "close", "ema50", "stop", "atr", "hype"]].round(2)
    quotes = {r.pop("symbol"): r for r in json.loads(q.to_json(orient="records"))}
    # last 120 daily returns (basis points) for the portfolio risk engine; prev_close keeps splits/bonuses from looking like crashes
    h = hist[hist.symbol.isin(quotes)]
    ret = h.assign(r=(h.close / h.prev_close.replace(0, np.nan) - 1) * 10000).pivot_table(index="date", columns="symbol", values="r").tail(120)
    bp = lambda s: [None if pd.isna(x) else int(round(x)) for x in s]
    for sym in ret.columns:
        quotes[sym]["r"] = bp(ret[sym])
    for sym, g in h.groupby("symbol"):
        quotes[sym]["odds"] = past_odds(g.sort_values("date"))
    for sym, g in (year if year is not None else hist).groupby("symbol"):   # 52-week range, split/bonus adjusted
        if sym not in quotes:
            continue
        g = g.sort_values("date").tail(252)
        level = (g.close / g.prev_close.replace(0, np.nan)).fillna(1.0).cumprod()
        f = level * g.close.iloc[-1] / level.iloc[-1] / g.close
        quotes[sym].update(hi52=round(float((g.high * f).max()), 2), lo52=round(float((g.low * f).min()), 2), n52=len(g))
    export_winners(year if year is not None else hist, {k: v.get("sector", "Unknown") for k, v in quotes.items()}, out)
    (out / "quotes.json").write_text(json.dumps(dict(asof=mkt["asof"], market=bp(ret.median(axis=1)), quotes=quotes),
                                                separators=(",", ":")))
    hdir = out / "history"; hdir.mkdir(exist_ok=True)
    (hdir / f"{asof:%Y%m%d}.json").write_text(json.dumps(dict(meta=mkt, top5_overall=top5_overall, top5=top5)))
    for k in ("top5_overall", "potential_top5", "potential_by_sector", "top5", "by_sector", "whales", "hype", "safe", "swing"):
        pd.DataFrame(payload[k]).to_csv(out / f"{k}.csv", index=False)
    print(f"Top sectors: {top_sectors}")
    print("Potential (low, turning):", [(r["symbol"], r["potential_score"]) for r in potential_top5], "| confirmed", int(df.is_potential.sum()), "early", int((df.potential_pool & ~df.is_potential).sum()))
    print("Top 5 overall:", [(r["symbol"], r["pick_type"]) for r in top5_overall])
    if bt:
        rows = {"v1": bt["overall_v1"], "v2": bt["overall_v2"], "v3": bt["overall"],
                **{f"Potential {h}d": v for h, v in bt["potential"].items()}}
        table = pd.DataFrame({k: v for k, v in rows.items() if v}).T
        table.to_csv(out / "backtest_compare.csv", index_label="book")
        print(f"Backtest {bt['first']}..{bt['last']} (net of {bt['cost_pct']:.2f}% cost, {bt['slippage_pct']}% slippage)")
        print(table[["trades", "days", "win_rate", "gross_ret", "avg_ret", "avg_r", "profit_factor", "max_dd"]].to_string())
    print(f"Whales {len(payload['whales'])} | Hype {len(payload['hype'])} | Safe {len(payload['safe'])} | "
          f"Swing {len(payload['swing'])}  -> {out/'latest.json'}")
    # V3 needs 253+ sessions (prior 252-session high); the 330-day window only holds about 237
    publish_v3_scan(year if year is not None else full_hist, sec, out, args.account, asof, demo=args.demo)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="synthetic data, no network")
    ap.add_argument("--cache", default="data")
    ap.add_argument("--out", default="out")
    ap.add_argument("--sectors", default="sectors.csv")
    ap.add_argument("--account", "--capital", type=float, default=16000, help="account size in rupees")
    ap.add_argument("--max-risk-pct", "--risk-pct", type=float, default=1.5, help="%% of account risked per trade")
    ap.add_argument("--slippage-pct", type=float, default=0.10, help="worse fill on next-day open entry, %%")
    ap.add_argument("--min-price", type=float, default=20)
    ap.add_argument("--min-turnover-cr", type=float, default=2.0)
    ap.add_argument("--hold", type=int, default=10, help="backtest max holding sessions")
    ap.add_argument("--bt-days", type=int, default=120, help="backtest window (sessions)")
    ap.add_argument("--bt-step", type=int, default=2, help="backtest every Nth session")
    ap.add_argument("--no-backtest", action="store_true")
    ap.add_argument("--no-deals", action="store_true")
    run(ap.parse_args())
