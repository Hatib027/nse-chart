"""Indicators, point-in-time universe, market intelligence and the three independent strategies.

Every value on row t uses bars up to and including t. A signal on t can only be filled on t+1.
"""
import re
import numpy as np
import pandas as pd
from v4 import config as C
from v4 import data as D

INDEX = "NIFTYBEES"
ETF = re.compile(r"(BEES|ETF|IETF|CASE)\d*$|ETF|^(LIQUID|GOLD\d|SILVER\d|SETF)|^(BANKNIFTY1|NIFTY1|GOLDADD)$")


def wilder(s, n=14):
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def indicators(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    o, h, l, c = d.open, d.high, d.low, d.close
    pc = c.shift()
    d["atr"] = wilder(pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1))
    up, dn = h.diff(), -l.diff()
    pdi = wilder(up.where((up > dn) & (up > 0), 0.0)) / d.atr
    mdi = wilder(dn.where((dn > up) & (dn > 0), 0.0)) / d.atr
    d["adx"] = wilder(100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan))
    gain, loss = wilder(c.diff().clip(lower=0)), wilder((-c.diff()).clip(lower=0))
    d["rsi"] = 100 * gain / (gain + loss).replace(0, np.nan)
    for n in (20, 50, 200):
        d[f"ema{n}"] = c.ewm(span=n, adjust=False, min_periods=n).mean()
    d["volx"] = d.qty / d.qty.shift().rolling(20).mean()
    for n in (5, 21, 63):
        d[f"ret{n}"] = c / c.shift(n) - 1
    d["turn"] = d.turnover_cr.rolling(C.UNIVERSE["turnover_window"]).median()
    d["bars"] = np.arange(1, len(d) + 1)
    d["jumped"] = d.jump.astype(float).rolling(C.GAP["block_sessions"], min_periods=1).max() > 0
    return d


def prepare(hist: pd.DataFrame, actions: pd.DataFrame, sectors: dict):
    """hist must already have passed data.integrity()."""
    by_action = {s: g for s, g in actions.groupby("symbol")}
    none = actions.iloc[0:0]
    data, events = {}, []
    for s, g in hist.groupby("symbol"):
        if len(g) < 60 or (ETF.search(s) and s != INDEX): continue
        adj, ev = D.adjust(g.sort_values("date"), by_action.get(s, none))
        data[s] = indicators(adj); events += ev
    if INDEX not in data:
        raise ValueError(f"{INDEX} history is required")
    index = data.pop(INDEX)
    cal = index.index
    wide = lambda col: pd.DataFrame({s: d[col] for s, d in data.items()}).reindex(cal)
    u = C.UNIVERSE
    close, turn, bars = wide("close"), wide("turn"), wide("bars")
    traded = close * 0 + 1
    raw = close / wide("factor")
    ok = traded.notna() & (bars >= u["warmup"]) & (turn >= u["min_turnover_cr"]) & (raw >= u["min_price"])
    member = ok & (turn.where(ok).rank(axis=1, ascending=False) <= u["size"])
    member &= ~wide("jumped").fillna(False).astype(bool)

    def breadth(n):
        e = wide(f"ema{n}")
        return 100 * (close > e).astype(float).where(member & e.notna()).mean(axis=1)

    change = wide("close").ffill(limit=1).diff()
    adv = (change > 0).where(member).sum(axis=1)
    dec = (change < 0).where(member).sum(axis=1)
    m = pd.DataFrame(index=cal)
    for n in (20, 50, 200):
        m[f"breadth{n}"] = breadth(n)
    m["advancers"], m["decliners"] = adv, dec
    m["ad_ratio"] = adv / dec.clip(lower=1)
    vol = index.close.pct_change().rolling(20).std() * np.sqrt(252)
    m["volatility"] = vol
    m["vol_ratio"] = vol / vol.rolling(252, min_periods=120).median()
    m["vol_class"] = np.select([m.vol_ratio > 1.5, m.vol_ratio < 0.8, m.vol_ratio.notna()], ["HIGH", "LOW", "NORMAL"], "")
    bull = (index.close > index.ema50) & (index.ema50 > index.ema200) & (m.breadth50 >= 50)
    bear = (index.close < index.ema200) | (m.breadth50 < 35)
    known = index.ema200.notna() & m.breadth50.notna() & m.vol_ratio.notna()
    m["regime"] = np.where(~known, "UNKNOWN", np.where(m.vol_ratio > 1.5, "HIGH_VOLATILITY",
                  np.where(bull, "BULLISH", np.where(bear, "BEARISH", "SIDEWAYS"))))

    # relative strength against the index, and cross-sectional rank inside the point-in-time universe
    rs = {n: wide(f"ret{n}").sub(index[f"ret{n}"], axis=0) for n in (5, 21, 63)}
    rs_pct = (0.2 * rs[5].where(member).rank(axis=1, pct=True) + 0.4 * rs[21].where(member).rank(axis=1, pct=True)
              + 0.4 * rs[63].where(member).rank(axis=1, pct=True))
    rs_pct = rs_pct.where(member).rank(axis=1, pct=True)

    names = sorted({v for s, v in sectors.items() if s in data})
    sect = {}
    for name in names:
        cols = [s for s in data if sectors.get(s) == name]
        mm = member[cols]
        enough = mm.sum(axis=1) >= 3
        row = {f"rs{n}": rs[n][cols].where(mm).mean(axis=1).where(enough) for n in (5, 21, 63)}
        row["momentum"] = 100 * (close[cols] > wide("ema20")[cols]).astype(float).where(mm).mean(axis=1).where(enough)
        sect[name] = pd.DataFrame(row)
    if sect:
        score = sum(w * pd.DataFrame({k: v[f"rs{n}"] for k, v in sect.items()}).rank(axis=1, pct=True)
                    for n, w in ((5, 0.2), (21, 0.4), (63, 0.4)))
        sector_rank = score.rank(axis=1, pct=True)
    else:
        sector_rank = pd.DataFrame(index=cal)
    return dict(data=data, index=index, cal=cal, member=member, market=m, rs=rs[63], rs_pct=rs_pct,
                sectors=sectors, sector_rank=sector_rank, sector_tables=sect, events=events)


# Each strategy returns (signal mask, ranking score) on the symbol's own bars.
def breakout(d, p, ctx):
    hi = d.high.shift().rolling(p["range_bars"]).max()
    lo = d.low.shift().rolling(p["range_bars"]).min()
    sig = ((hi - lo <= p["max_range_atr"] * d.atr.shift()) & (d.close > hi) & (d.volx >= p["min_volx"])
           & (d.adx >= p["min_adx"]) & (ctx["sector_rank"] >= 1 - p["sector_top_frac"]) & (d.close > d.ema50))
    return sig, d.volx


def pullback(d, p, ctx):
    n = p["pull_bars"]
    touched = (d.low - d.ema20 - p["touch_atr"] * d.atr).rolling(n).min() <= 0
    held = (d.close - d.ema50).rolling(n).min() > 0
    pulled = d.low.rolling(n).min() < d.high.rolling(20).max() - d.atr
    reversal = (d.close > d.open) & (d.close > d.high.shift()) & (d.close > d.ema20)
    sig = ((d.ema20 > d.ema50) & (d.ema50 > d.ema200) & touched & held & pulled & reversal
           & d.rsi.between(p["min_rsi"], p["max_rsi"]) & (d.volx >= p["min_volx"]) & (ctx["rs"] > p["min_rs"]))
    return sig, ctx["rs_pct"]


def momentum(d, p, ctx):
    n = p["hl_bars"]
    higher = (d.high.rolling(n).max() > d.high.shift(n).rolling(n).max()) & (d.low.rolling(n).min() > d.low.shift(n).rolling(n).min())
    accel = (d.ret21 > 0) & (d.ret21 > d.ret63 / 3)
    expanding = d.qty.rolling(5).mean() >= p["min_volx"] * d.qty.shift(5).rolling(20).mean()
    sig = ((ctx["rs_pct"] >= p["min_rs_pct"]) & higher & accel & (d.adx >= p["min_adx"]) & expanding
           & (d.close > d.ema20) & (d.ema20 > d.ema50))
    return sig, ctx["rs_pct"]


FUNCS = dict(breakout=breakout, pullback=pullback, momentum=momentum)


def signals(prep, name, p, gated=True):
    """{date: [candidate, ...]} best first. gated=False ignores the regime filter (for regime analysis)."""
    out = {}
    cal, regime = prep["cal"], prep["market"].regime
    for s, d in prep["data"].items():
        sector = prep["sectors"].get(s, "Other")
        at = lambda f: f[s].reindex(d.index) if s in f else pd.Series(np.nan, index=d.index)
        rank = prep["sector_rank"]
        ctx = dict(rs=at(prep["rs"]), rs_pct=at(prep["rs_pct"]),
                   sector_rank=rank[sector].reindex(d.index) if sector in rank else pd.Series(np.nan, index=d.index))
        sig, score = FUNCS[name](d, p, ctx)
        sig &= prep["member"][s].reindex(d.index, fill_value=False).astype(bool)
        for day in d.index[sig.fillna(False).values]:
            r = regime.get(day)
            if r is None or r == "UNKNOWN" or (gated and r not in p["regimes"]): continue
            x = d.loc[day]
            out.setdefault(day, []).append(dict(symbol=s, sector=sector, regime=r, score=float(score.loc[day]),
                                                 atr=float(x.atr), close=float(x.close), factor=float(x.factor),
                                                 turn=float(x.turn)))
    for day in out:
        out[day].sort(key=lambda c: (-c["score"], c["symbol"]))
    return out
