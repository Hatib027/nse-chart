"""Independent V3 NSE swing scanner. Does not alter V1/V2 scoring or outputs.

Usage: python v3_engine.py signals [--offline]
Requires the existing NSE bhavcopy cache in ./data and sectors.csv.
"""
from __future__ import annotations
import argparse, json, math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd
import nse_scanner as ns

IST = timezone(timedelta(hours=5, minutes=30))
MIN_BARS = 210
MIN_TURNOVER_CR = 5.0
RISK_PER_TRADE = 0.005
MAX_POSITION_FRACTION = 0.20
MAX_ADTV_FRACTION = 0.01
CAPITAL_DEFAULT = 1_000_000.0
SCORE_WEIGHTS = {"technical": .25, "sector": .20, "relative_strength": .20,
                 "volume": .15, "fundamental": .10, "risk_reward": .10}


def _finite(v: Any) -> bool:
    try: return bool(np.isfinite(float(v)))
    except (TypeError, ValueError): return False


def _num(v: Any, digits: int = 2):
    return round(float(v), digits) if _finite(v) else None


def _clip(v: float) -> float:
    return float(np.clip(v, 0.0, 1.0)) if _finite(v) else 0.0


def _adjusted(g: pd.DataFrame) -> pd.DataFrame:
    """Causal split/bonus adjustment anchored to the first available observation."""
    g = g.sort_values("date").copy().set_index("date")
    level = (g.close / g.prev_close.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan).fillna(1.0).cumprod()
    factor = (level / g.close.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan)
    factor = factor / factor.iloc[0]
    out = pd.DataFrame(index=g.index)
    for c in ("open", "high", "low", "close"):
        out[c] = g[c].astype(float) * factor
    out["factor"] = factor
    out["qty"] = pd.to_numeric(g.qty, errors="coerce")
    out["turnover_cr"] = pd.to_numeric(g.turnover_cr, errors="coerce")
    return out.replace([np.inf, -np.inf], np.nan)


def indicators(g: pd.DataFrame) -> pd.DataFrame:
    d = _adjusted(g)
    c, h, l = d.close, d.high, d.low
    pc = c.shift(1)
    tr = pd.concat([(h-l), (h-pc).abs(), (l-pc).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    up, down = h.diff(), -l.diff()
    plus = up.where((up > down) & (up > 0), 0.0)
    minus = down.where((down > up) & (down > 0), 0.0)
    pdi = 100 * plus.ewm(alpha=1/14, adjust=False, min_periods=14).mean() / d.atr
    mdi = 100 * minus.ewm(alpha=1/14, adjust=False, min_periods=14).mean() / d.atr
    dx = 100 * (pdi-mdi).abs() / (pdi+mdi).replace(0, np.nan)
    d["adx"] = dx.ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    d["rsi"] = 100 - 100/(1 + gain / loss.replace(0, np.nan))
    for n in (9, 20, 50, 200):
        d[f"ema{n}"] = c.ewm(span=n, adjust=False, min_periods=n).mean()
    macd = c.ewm(span=12, adjust=False, min_periods=12).mean() - c.ewm(span=26, adjust=False, min_periods=26).mean()
    d["macd"] = macd
    d["macd_signal"] = macd.ewm(span=9, adjust=False, min_periods=9).mean()
    d["macd_hist"] = d.macd - d.macd_signal
    d["vol20"] = d.qty.shift(1).rolling(20, min_periods=20).mean()
    d["volx"] = d.qty / d.vol20.replace(0, np.nan)
    d["turn20"] = d.turnover_cr.rolling(20, min_periods=20).mean()
    for n in (5, 21, 63, 126, 252): d[f"ret{n}"] = c / c.shift(n) - 1
    d["prior_high20"] = h.shift(1).rolling(20, min_periods=20).max()
    d["prior_high10"] = h.shift(1).rolling(10, min_periods=10).max()
    d["swing_low10"] = l.rolling(10, min_periods=10).min()
    d["high252"] = h.rolling(252, min_periods=252).max()
    d["prior_high252"] = h.shift(1).rolling(252, min_periods=252).max()
    d["low252"] = l.rolling(252, min_periods=100).min()
    d["atr_pct"] = d.atr / c.replace(0, np.nan)
    d["hv20"] = c.pct_change().rolling(20, min_periods=20).std() * np.sqrt(252)
    d["volatility_ratio"] = d.hv20 / d.hv20.rolling(120, min_periods=60).median().replace(0, np.nan)
    d["breakout_flag"] = c > d.prior_high20
    pos = pd.Series(np.arange(len(d)), index=d.index, dtype=float)
    last_breakout_pos = pos.where(d.breakout_flag).ffill()
    d["bars_since_breakout"] = pos - last_breakout_pos
    d["last_breakout_level"] = d.prior_high20.where(d.breakout_flag).ffill()
    return d


PRICE_COLUMNS = ("open", "high", "low", "close", "atr", "ema9", "ema20", "ema50", "ema200", "macd", "macd_signal",
                 "macd_hist", "prior_high20", "prior_high10", "swing_low10", "high252", "prior_high252", "low252",
                 "last_breakout_level")


def _market_prices(x: pd.Series) -> pd.Series:
    """Convert one day's adjusted row back to the prices actually traded that day."""
    x = x.copy()
    factor = x.get("factor")
    if _finite(factor) and factor > 0:
        for c in PRICE_COLUMNS:
            if c in x.index:
                x[c] = x[c] / factor
    return x


def _index_symbol(hist: pd.DataFrame) -> str | None:
    for name in ("NIFTY50", "NIFTY 50", "NIFTYBEES"):
        if name in set(hist.symbol): return name
    return None


def market_regime(data: dict[str, pd.DataFrame], asof: pd.Timestamp, market_prices: bool = False) -> dict:
    index_symbol = next((s for s in ("NIFTY50", "NIFTY 50", "NIFTYBEES") if s in data), None)
    if not index_symbol or asof not in data[index_symbol].index:
        return {"classification": "UNKNOWN", "label": "Insufficient index data", "index_symbol": index_symbol,
                "breadth_pct": None, "volatility": None, "ema": {}}
    ix = data[index_symbol].loc[:asof]
    x = _market_prices(ix.iloc[-1]) if market_prices else ix.iloc[-1]
    eligible = [g.loc[asof] for s, g in data.items() if s != index_symbol and asof in g.index and _finite(g.loc[asof].get("ema50"))]
    breadth = 100 * np.mean([r.close > r.ema50 for r in eligible]) if eligible else np.nan
    trend_up = x.close > x.ema20 > x.ema50 > x.ema200
    trend_down = x.close < x.ema20 < x.ema50 < x.ema200
    vol_ratio = x.volatility_ratio
    if _finite(breadth) and breadth >= 55 and trend_up and (not _finite(vol_ratio) or vol_ratio < 1.5):
        cls = "BULLISH"
    elif (_finite(breadth) and breadth <= 40 and trend_down) or (_finite(vol_ratio) and vol_ratio >= 1.8 and x.close < x.ema50):
        cls = "BEARISH"
    else: cls = "SIDEWAYS"
    return {"classification": cls, "label": cls.title(), "index_symbol": index_symbol,
            "close": _num(x.close), "ema": {f"ema{n}": _num(x[f"ema{n}"]) for n in (20,50,200)},
            "above_ema20": bool(x.close > x.ema20), "above_ema50": bool(x.close > x.ema50),
            "above_ema200": bool(x.close > x.ema200), "breadth_pct": _num(breadth,1),
            "volatility": _num(x.hv20,3), "volatility_ratio": _num(vol_ratio,2)}


def _sector_analysis(data, sectors, index_row, asof):
    rows = []
    idx_returns = {n: float(index_row[f"ret{n}"]) if _finite(index_row.get(f"ret{n}")) else np.nan for n in (5,21,63)}
    for sector in sorted(set(sectors.values())):
        members = [s for s, sec in sectors.items() if sec == sector and s in data and asof in data[s].index]
        snapshots = [data[s].loc[asof] for s in members]
        snapshots = [x for x in snapshots if _finite(x.close) and _finite(x.ema50)]
        if not snapshots: continue
        rel = {}
        for n in (5,21,63):
            vals = [float(x[f"ret{n}"]) - idx_returns[n] for x in snapshots if _finite(x.get(f"ret{n}")) and _finite(idx_returns[n])]
            rel[str(n)] = float(np.mean(vals)) if vals else np.nan
        breadth = float(np.mean([x.close > x.ema50 for x in snapshots]))
        momentum = float(np.mean([x.close > x.ema20 and x.ema9 > x.ema20 for x in snapshots]))
        score = 100 * (.20*_clip((rel["5"] + .05)/.10) + .35*_clip((rel["21"] + .10)/.20)
                       + .25*_clip((rel["63"] + .15)/.30) + .10*breadth + .10*momentum)
        raw = {str(n): float(np.mean([x[f"ret{n}"] for x in snapshots if _finite(x.get(f"ret{n}"))]))
               if any(_finite(x.get(f"ret{n}")) for x in snapshots) else np.nan for n in (5,21,63)}
        rows.append({"sector": sector, "stocks": len(snapshots), "rs_1w": _num(rel["5"],4),
                     "rs_1m": _num(rel["21"],4), "rs_3m": _num(rel["63"],4),
                     "ret_1w": _num(raw["5"],4), "ret_1m": _num(raw["21"],4), "ret_3m": _num(raw["63"],4),
                     "breadth_pct": _num(breadth*100,1), "momentum_pct": _num(momentum*100,1), "score": round(score,1)})
    return sorted(rows, key=lambda r: r["score"], reverse=True)


def _fundamental_score(f: dict | None) -> tuple[float, str, list[str], list[str]]:
    if not f: return 5.0, "MISSING", [], ["Fundamental data unavailable; neutral score used"]
    stamp=f.get("lastUpdated")
    if stamp:
        try:
            updated=pd.Timestamp(stamp)
            if updated.tzinfo is None: updated=updated.tz_localize("UTC")
            if pd.Timestamp.now(tz="UTC")-updated > pd.Timedelta(days=14):
                return 5.0, "STALE", [], ["Fundamental snapshot older than 14 days; neutral score used"]
        except Exception:
            return 5.0, "STALE", [], ["Fundamental timestamp invalid; neutral score used"]
    checks, reasons, risks = [], [], []
    roe=f.get("roe"); debt=f.get("debtToEquity"); margin=f.get("netMargin")
    growth=f.get("revenueGrowth"); fcf=f.get("freeCashflow")
    if _finite(roe): checks.append(_clip(float(roe)/25)); (reasons if roe >= 15 else risks).append(f"ROE {roe:.1f}%")
    if _finite(debt): checks.append(1-_clip(float(debt)/2)); (reasons if debt <= .7 else risks).append(f"Debt/equity {debt:.2f}")
    if _finite(margin): checks.append(_clip(float(margin)/20)); (reasons if margin >= 10 else risks).append(f"Net margin {margin:.1f}%")
    if _finite(growth): checks.append(_clip((float(growth)+10)/35)); (reasons if growth > 0 else risks).append(f"Revenue growth {growth:.1f}%")
    if _finite(fcf): checks.append(1.0 if fcf > 0 else 0.0); (reasons if fcf > 0 else risks).append("Positive free cash flow" if fcf > 0 else "Negative free cash flow")
    blended = (sum(checks) + .5*(5-len(checks))) / 5
    state = "AVAILABLE" if len(checks) >= 4 else "PARTIAL" if checks else "MISSING"
    return 10*float(blended), state, reasons, risks


def _stock_setup(x: pd.Series) -> tuple[str | None, bool, list[str], list[str]]:
    reasons, risks = [], []
    required = ["close","ema9","ema20","ema50","ema200","rsi","adx","atr","volx","turn20","macd_hist"]
    if any(not _finite(x.get(k)) for k in required): return None, False, [], ["Insufficient indicator history"]
    trend = x.close > x.ema50 > x.ema200 and x.ema9 > x.ema20
    if not trend: return None, False, [], ["EMA trend alignment not confirmed"]
    if x.adx >= 18: reasons.append(f"ADX {x.adx:.1f} confirms trend strength")
    if x.macd_hist > 0: reasons.append("MACD histogram positive")
    if x.close > x.ema20: reasons.append("Close above EMA20")
    breakout = x.close > x.prior_high20 and x.volx >= 1.5
    retest = (_finite(x.get("bars_since_breakout")) and 1 <= x.bars_since_breakout <= 10
              and _finite(x.get("last_breakout_level"))
              and x.low <= x.last_breakout_level + .35*x.atr
              and x.low >= x.last_breakout_level - .75*x.atr
              and x.close > x.last_breakout_level and x.close > x.ema20 and x.volx >= .9)
    pullback = x.low <= x.ema20 + .35*x.atr and x.close > x.ema20 and 48 <= x.rsi <= 68 and x.close > x.open
    momentum = x.ema9 > x.ema20 > x.ema50 and 55 <= x.rsi <= 72 and x.adx >= 20 and x.volx >= 1.2
    if breakout:
        reasons += ["20-day closing breakout", f"Volume {x.volx:.1f}× 20-day average"]
        return "BREAKOUT", True, reasons, risks
    if retest:
        reasons += ["Successful retest of recent breakout level", "Close held above breakout support"]
        return "BREAKOUT_RETEST", True, reasons, risks
    if pullback:
        reasons.append("EMA20 pullback with bullish close")
        return "PULLBACK", True, reasons, risks
    if momentum:
        reasons.append("EMA momentum stack confirmed")
        return "MOMENTUM", True, reasons, risks
    near = x.close > x.ema20 and x.rsi >= 45 and x.adx >= 15
    if near:
        risks.append("Setup is developing; wait for breakout/pullback confirmation")
        return "DEVELOPING", False, reasons, risks
    return None, False, reasons, ["No valid breakout, pullback or momentum setup"]


def analyze(hist: pd.DataFrame, sectors: dict[str,str], fundamentals: dict | None = None,
            capital: float = CAPITAL_DEFAULT, asof: pd.Timestamp | None = None) -> dict:
    if hist.empty: raise ValueError("No historical NSE data supplied")
    hist = hist.copy(); hist["date"] = pd.to_datetime(hist.date)
    asof = pd.Timestamp(asof or hist.date.max())
    hist = hist[hist.date <= asof]
    data = {s: indicators(g) for s,g in hist.groupby("symbol") if len(g) >= MIN_BARS}
    # live scan: show today's real prices (the backtest keeps the adjusted scale it simulates on)
    return analyze_data(data, sectors, fundamentals, capital, asof, market_prices=True)


def analyze_data(data: dict[str, pd.DataFrame], sectors: dict[str,str], fundamentals: dict | None = None,
                 capital: float = CAPITAL_DEFAULT, asof: pd.Timestamp | None = None,
                 market_prices: bool = False, top: int | None = 10) -> dict:
    """Score precomputed causal indicator frames; used by live scan and efficient walk-forward."""
    if not data: raise ValueError("No prepared historical market data supplied")
    asof = pd.Timestamp(asof or max(g.index.max() for g in data.values()))
    ix_symbol = next((s for s in ("NIFTY50","NIFTY 50","NIFTYBEES") if s in data), None)
    if not ix_symbol: raise ValueError("NIFTY50/NIFTYBEES history is unavailable; V3 will not invent index data")
    # For precomputed full-history frames, never fall forward to a later index bar.
    eligible_index_dates = data[ix_symbol].index[data[ix_symbol].index <= asof]
    if len(eligible_index_dates) == 0: raise ValueError("No index observation exists on or before requested as-of date")
    asof = eligible_index_dates.max()
    index_row = data[ix_symbol].loc[asof]
    regime = market_regime(data, asof, market_prices)
    sector_rows = _sector_analysis(data, sectors, index_row, asof)
    sector_map = {r["sector"]: r for r in sector_rows}
    index_rs = {n: float(index_row[f"ret{n}"]) if _finite(index_row.get(f"ret{n}")) else np.nan for n in (5,21,63)}
    rows=[]
    for sym,g in data.items():
        if sym == ix_symbol or asof not in g.index: continue
        x=_market_prices(g.loc[asof]) if market_prices else g.loc[asof]; sec=sectors.get(sym,"Other"); sr=sector_map.get(sec)
        if not sr or not _finite(x.close) or x.close <= 0 or not _finite(x.turn20) or x.turn20 < MIN_TURNOVER_CR:
            continue
        if not all(_finite(x.get(k)) for k in ("ema9","ema20","ema50","ema200","rsi","adx","atr","volx","macd_hist")):
            continue
        rs_stock = float(x.ret63-index_rs[63]) if _finite(x.get("ret63")) and _finite(index_rs[63]) else np.nan
        sector_rs = sr.get("rs_3m")
        setup, confirmed, bullish, bearish = _stock_setup(x)
        if not setup: continue
        fund_score, fund_state, fund_reasons, fund_risks = _fundamental_score((fundamentals or {}).get(sym))
        technical = 25*(.25*_clip((x.adx-15)/25)+.20*_clip((x.rsi-45)/30)+.20*float(x.ema9>x.ema20>x.ema50>x.ema200)
                        +.15*float(x.macd_hist>0)+.20*_clip((x.close/x.ema20-1+.03)/.08))
        sector_score = 20*float(sr["score"])/100
        rs_score = 20*_clip((rs_stock+.10)/.25)
        volume_score = 15*_clip(float(x.volx)/2.0)
        # ATR stop is fixed from the signal close; entry is a zone around the close.
        entry_low=float(x.close); entry_high=float(x.close + .20*x.atr)
        entry=(entry_low+entry_high)/2
        stop=max(0.01, entry-1.5*float(x.atr))
        risk=entry-stop
        rr=2.0 if risk>0 else 0.0
        prior_resistance=float(x.prior_high252) if _finite(x.get("prior_high252")) else np.nan
        # Above the prior 252-session high is price discovery; otherwise respect the known overhead level.
        room=(3*risk if _finite(prior_resistance) and entry >= prior_resistance else prior_resistance-entry) if _finite(prior_resistance) else np.nan
        t1=entry+risk; t2=entry+2*risk
        t3=entry+3*risk if _finite(room) and room >= 3*risk else None
        rr_score=10*_clip(room/(2*risk)) if _finite(room) and risk>0 else 0.0
        rr=min(room/risk,3.0) if _finite(room) and risk>0 else 0.0
        total=technical+sector_score+rs_score+volume_score+fund_score+rr_score
        status="READY" if regime["classification"] == "BULLISH" and confirmed and total >= 65 else "WAIT"
        if total < 65: bearish.append("Composite score below the 65-point eligibility threshold")
        if regime["classification"] == "BEARISH": bearish.append("Market regime is bearish; new long entries blocked")
        elif regime["classification"] == "SIDEWAYS": bearish.append("Market regime is sideways; wait for bullish confirmation")
        if rs_stock <= 0: bearish.append("Stock underperforming NIFTY over 3 months")
        if x.rsi >= 72: bearish.append("RSI elevated; chasing risk")
        if x.atr_pct >= .06: bearish.append("High ATR percentage / elevated volatility")
        if fund_state != "AVAILABLE": bearish.append("Fundamental coverage incomplete")
        quantity=int(min(capital*RISK_PER_TRADE/risk, capital*MAX_POSITION_FRACTION/entry,
                         x.turn20*1e7*MAX_ADTV_FRACTION/entry)) if risk>0 else 0
        if status != "READY": quantity=0
        rows.append({"symbol":sym,"sector":sec,"setup":setup,"status":status,"score":round(total,1),
          "score_parts":{"technical":round(technical,2),"sector":round(sector_score,2),"relative_strength":round(rs_score,2),
                         "volume":round(volume_score,2),"fundamental":round(fund_score,2),"risk_reward":round(rr_score,2)},
          "close":_num(x.close),"entry_low":_num(entry_low),"entry_high":_num(entry_high),"entry":_num(entry),"stop":_num(stop),
          "target1":_num(t1),"target2":_num(t2),"target3":_num(t3),"risk_reward":round(rr,2) if risk>0 else None,
          "atr":_num(x.atr),"atr_pct":_num(x.atr_pct*100,2),"rsi":_num(x.rsi),"macd_hist":_num(x.macd_hist),"adx":_num(x.adx),
          "ema9":_num(x.ema9),"ema20":_num(x.ema20),"ema50":_num(x.ema50),"ema200":_num(x.ema200),
          "volx":_num(x.volx),"turnover_cr":_num(x.turn20),"rs_nifty_3m":_num(rs_stock*100,2),
          "rs_sector_3m":_num((float(x.ret63)-float(sr.get("ret_3m") or 0))*100,2) if _finite(x.get("ret63")) else None,
          "fundamental_state":fund_state,"quantity":quantity,"capital_required":_num(quantity*entry),
          "expected_holding_days":15 if setup in ("BREAKOUT","MOMENTUM") else 12,
          "bullish_reasons":(bullish+fund_reasons)[:6],"bearish_risks":(bearish+fund_risks)[:6],
          "invalidation":"Daily close below stop, loss of EMA50 trend, or sector leadership breakdown."})
    # Reject any malformed/negative RR opportunities; never manufacture a top-10 list.
    eligible=[r for r in rows if r["risk_reward"] is not None and r["risk_reward"] >= 2 and r["stop"] < r["entry"] and r["target2"] > r["entry"]]
    eligible.sort(key=lambda r:(r["status"]!="READY",-r["score"]))
    return {"asof":str(asof.date()),"generated":datetime.now(IST).isoformat(timespec="seconds"),
            "data_source":"NSE EQ bhavcopy cache","index_symbol":ix_symbol,"regime":regime,
            "sectors":sector_rows[:12],"candidates":eligible[:top],"candidate_count":len(eligible),
            "weights":{k:v*100 for k,v in SCORE_WEIGHTS.items()},
            "methodology":{"minimum_turnover_cr":MIN_TURNOVER_CR,"minimum_rr":2.0,"risk_per_trade_pct":RISK_PER_TRADE*100,
             "capital":capital,"note":"Experimental rules. Prices and indicators are computed only from supplied historical bars."}}


def load_inputs(args):
    end=datetime.now(IST).date()
    hist=ns.load_history(Path(args.cache),end,calendar_days=args.calendar_days,offline=args.offline)
    sec_df=ns.load_sectors(Path(args.sectors))
    sectors=dict(zip(sec_df.symbol.astype(str),sec_df.sector.astype(str)))
    fp=Path(args.fundamentals)
    fundamentals=json.loads(fp.read_text()) if fp.exists() else {}
    return hist,sectors,fundamentals


def main():
    ap=argparse.ArgumentParser(); ap.add_argument("mode",choices=["signals"])
    ap.add_argument("--cache",default="data"); ap.add_argument("--sectors",default="sectors.csv")
    ap.add_argument("--fundamentals",default="public/data/fundamentals.json"); ap.add_argument("--calendar-days",type=int,default=520)
    ap.add_argument("--capital",type=float,default=CAPITAL_DEFAULT); ap.add_argument("--offline",action="store_true")
    ap.add_argument("--out",default="public/data/v3_dashboard.json"); args=ap.parse_args()
    hist,sectors,fundamentals=load_inputs(args)
    result=analyze(hist,sectors,fundamentals,args.capital)
    out=Path(args.out); out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(result,allow_nan=False,separators=(",",":")))
    print(f"V3 {result['asof']}: {result['regime']['classification']}; {len(result['candidates'])} eligible candidates -> {out}")

if __name__=="__main__": main()
