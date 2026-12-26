"""Common-assumption walk-forward comparison for existing V1, V2 and independent V3.

All versions use next-session open entries, 1.5 ATR initial stops, 2R targets,
15-session time exits, identical slippage and round-trip costs. Signals are
recomputed using data available on each signal date only.
"""
from __future__ import annotations
import argparse, csv, json
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pandas as pd
import nse_scanner as ns
import v3_engine as v3

SLIPPAGE_PER_SIDE = 0.001
ROUND_TRIP_COST = 0.003
MAX_HOLD = 15
SIGNAL_STEP = 5
CAPITAL = 1_000_000.0


def _simulate(history, symbol, signal_day, atr, slip=SLIPPAGE_PER_SIDE, sessions=None):
    """Execute a signal using only the symbol's next-session bars."""
    if isinstance(history, dict):
        g=history.get(symbol)
        if g is None: return None
        all_sessions=sessions
    else:  # convenient public/test interface; the production run passes pre-grouped bars
        g=history[history.symbol==symbol].sort_values("date").reset_index(drop=True)
        all_sessions=sorted(history.loc[history.date>signal_day,"date"].unique())
        all_sessions=[pd.Timestamp(signal_day)]+[pd.Timestamp(x) for x in all_sessions]
    if g is None or len(g)<2 or not np.isfinite(atr) or atr<=0: return None
    dates=pd.to_datetime(g.date).to_numpy()
    signal_np=np.datetime64(pd.Timestamp(signal_day))
    i=int(np.searchsorted(dates,signal_np,side="right"))-1
    if i<0 or dates[i]!=signal_np or i+1>=len(g): return None
    if all_sessions is not None:
        session_dates=np.asarray(all_sessions,dtype="datetime64[ns]")
        si=int(np.searchsorted(session_dates,signal_np,side="left"))
        if si+1>=len(session_dates) or dates[i+1]!=session_dates[si+1]: return None
    fwd=g.iloc[i+1:i+1+MAX_HOLD]
    if fwd.empty: return None
    first=fwd.iloc[0]; entry=float(first.open)*(1+slip)
    signal_close=float(g.iloc[i].close)
    if entry > signal_close + 1.5*atr: return None
    risk=1.5*atr; stop=entry-risk; target=entry+2*risk
    exit_px=float(fwd.iloc[-1].close); reason="TIME"; exit_day=fwd.iloc[-1].date; held=len(fwd)
    for bar_no,(_,bar) in enumerate(fwd.iterrows(),start=1):
        # Conservative ambiguity handling: stop wins if both levels trade in one candle.
        if float(bar.low)<=stop:
            exit_px=min(float(bar.open),stop); reason="STOP"; exit_day=bar.date; held=bar_no; break
        if float(bar.high)>=target:
            exit_px=max(float(bar.open),target); reason="TARGET"; exit_day=bar.date; held=bar_no; break
    exit_px*=1-slip
    gross=(exit_px-entry)/entry
    net=gross-ROUND_TRIP_COST
    r_multiple=(exit_px-entry-ROUND_TRIP_COST*entry)/risk
    return {"symbol":symbol,"signal_date":str(pd.Timestamp(signal_day).date()),"entry_date":str(pd.Timestamp(first.date).date()),
            "exit_date":str(pd.Timestamp(exit_day).date()),"net_return":net,"r":r_multiple,"reason":reason,
            "holding_days":held}


def _stats(trades):
    if not trades: return {"trades":0,"win_rate":None,"net_avg_return_pct":None,"avg_r":None,
                          "profit_factor":None,"expectancy_r":None,"max_drawdown_pct":None}
    rets=np.array([t["net_return"] for t in trades],float); rs=np.array([t["r"] for t in trades],float)
    wins=rets[rets>0]; losses=rets[rets<0]
    # Equal-risk sequential trade equity is a comparable trade-sequence DD, not a live portfolio DD.
    eq=[1.0]
    for r in rs: eq.append(eq[-1]*(1+0.005*r))
    eq=np.asarray(eq); dd=(eq/np.maximum.accumulate(eq)-1).min()*100
    return {"trades":len(trades),"win_rate":round(float((rets>0).mean()*100),2),
      "net_avg_return_pct":round(float(rets.mean()*100),3),"avg_r":round(float(rs.mean()),3),
      "profit_factor":round(float(wins.sum()/-losses.sum()),3) if losses.sum()<0 else None,
      "expectancy_r":round(float(rs.mean()),3),"max_drawdown_pct":round(float(dd),2),
      "avg_holding_days":round(float(np.mean([t["holding_days"] for t in trades])),1)}


def _pick_v3(prepared, sectors, fundamentals, day):
    try: result=v3.analyze_data(prepared,sectors,fundamentals,capital=CAPITAL,asof=day,market_prices=True)
    except (ValueError,KeyError): return []
    return [r for r in result["candidates"] if r["status"]=="READY"][:5]


def audit_existing_swing_report(path: Path):
    """Reconcile stored V2 pullback expectancy to its serialized trade R values.

    The existing swing engine defines R as net PnL / initial rupee risk. Its
    JSON trade rows do not serialize initial risk, so denominator-level audit
    cannot be independently reproduced from that artifact alone.
    """
    comparison_path=Path("public/backtest_compare.csv")
    scanner_v2_avg_r=None
    if comparison_path.exists():
        try:
            with comparison_path.open(newline="",encoding="utf-8-sig") as handle:
                scanner_v2_avg_r=next((float(row["avg_r"]) for row in csv.DictReader(handle)
                                       if row.get("book","").strip().lower()=="v2" and row.get("avg_r")),None)
        except Exception:
            scanner_v2_avg_r=None
    if not path.exists():
        return {"existing_report_path":str(path),"scanner_comparison_path":str(comparison_path),
                "scanner_v2_avg_r":scanner_v2_avg_r,"status":"PARTIAL",
                "note":"The swing-engine report is unavailable; the legacy scanner V2 figure is read separately if present."}
    try:
        report=json.loads(path.read_text()); pull=report.get("results",{}).get("pullback",{})
        oos=pull.get("out_of_sample",{}); eq=pull.get("equity",[]); trades=pull.get("trades",[])
        cut_date=eq[int(len(eq)*.6)][0] if eq else None
        parsed=[t for t in trades if t.get("r") is not None and t.get("exit_date")]
        by_exit=[float(t["r"]) for t in parsed if cut_date and t["exit_date"]>=cut_date]
        by_entry=[float(t["r"]) for t in parsed if cut_date and t.get("entry_date") and t["entry_date"]>=cut_date]
        crossing=sum(1 for t in parsed if cut_date and t.get("entry_date") and t["entry_date"]<cut_date<=t["exit_date"])
        return {"existing_report_path":str(path),"scanner_comparison_path":str(comparison_path),"status":"READ",
          "scanner_v2_avg_r":scanner_v2_avg_r,"reported_pullback_oos_expectancy_r":oos.get("expectancy_r"),
          "cut_date_reconstructed_from_equity":cut_date,
          "mean_r_by_exit_date":round(float(np.mean(by_exit)),4) if by_exit else None,
          "mean_r_by_entry_date":round(float(np.mean(by_entry)),4) if by_entry else None,
          "boundary_crossing_trades":crossing,"serialized_oos_trade_count_by_exit":len(by_exit),
          "note":"The existing scanner comparison CSV's V2 row is reported separately from swing_engine's pullback strategy. The negative pullback OOS expectancy is not the V2 scanner row. swing_engine.metrics computes each trade R as net PnL divided by initial risk; report() assigns periods by EXIT date. The trade JSON omits initial risk, so the denominator cannot be independently recalculated. Entry-date vs exit-date means and boundary-crossing count are exposed to audit period attribution. This existing event-driven metric is not directly comparable to the common-assumption benchmark below."}
    except Exception as exc:
        return {"existing_report_path":str(path),"status":"INVALID","note":f"Could not audit existing report: {exc}"}


def run(hist,sectors,fundamentals,years=5):
    hist=hist.copy(); hist.date=pd.to_datetime(hist.date)
    end=hist.date.max(); start=end-pd.Timedelta(days=365*years+400); hist=hist[hist.date>=start]
    dates=sorted(hist.date.unique())
    # All engines share the same signal dates and forward execution window.
    signal_dates=dates[210:-MAX_HOLD:SIGNAL_STEP]
    if len(signal_dates)<30: raise ValueError("Insufficient cached history for a meaningful V1/V2/V3 comparison")
    records={"v1":[],"v2":[],"v3":[]}
    # Indicator series are causal and are computed once; each snapshot reads only rows <= its date.
    prepared={sym:v3.indicators(g) for sym,g in hist.groupby("symbol") if len(g)>=v3.MIN_BARS}
    by_symbol={sym:g.sort_values("date").reset_index(drop=True) for sym,g in hist.groupby("symbol")}
    sessions=np.asarray(dates,dtype="datetime64[ns]")
    args=SimpleNamespace(min_price=20.0,min_turnover_cr=5.0,account=CAPITAL,max_risk_pct=.5,
                         slippage_pct=SLIPPAGE_PER_SIDE*100,hold=MAX_HOLD,bt_days=100,bt_step=SIGNAL_STEP)
    # No point-in-time fundamental snapshots exist in the supplied project archive.
    # Use neutral fundamental scores in every historical fold rather than leaking today's data backwards.
    historical_fundamentals={}
    failed=0
    sector_frame=pd.DataFrame({"symbol":list(sectors),"sector":list(sectors.values())})
    for i,day in enumerate(signal_dates):
        day=pd.Timestamp(day)
        # Same 420-day window as the live scan, and only names build() would keep, to stay within CI time.
        past=hist[(hist.date<=day)&(hist.date>day-pd.Timedelta(days=420))]
        recent=past.groupby("symbol").tail(20).groupby("symbol").agg(turn=("turnover_cr","mean"),close=("close","last"))
        keep=recent[(recent.turn>=args.min_turnover_cr)&(recent.close>=args.min_price)].index
        past=past[past.symbol.isin(keep)]
        try:
            df,secs,tops=ns.build(past, sector_frame, args, deals=None)
            p1=ns.pick_overall_v1(df,n=5,per_sector=2)
            p2=ns.pick_overall_v2(df,n=5,per_sector=2)
            for key,idxs in (("v1",p1),("v2",p2)):
                for idx in idxs:
                    row=df.loc[idx]; trade=_simulate(by_symbol,row.symbol,day,float(row.atr),sessions=sessions)
                    if trade: records[key].append(trade)
        except Exception as exc:
            failed+=1
            if failed==1: print(f"V1/V2 failed on {day.date()}: {type(exc).__name__}: {exc}",flush=True)
        for row in _pick_v3(prepared,sectors,historical_fundamentals,pd.Timestamp(day)):
            trade=_simulate(by_symbol,row["symbol"],day,float(row["atr"]),sessions=sessions)
            if trade: records["v3"].append(trade)
        if (i+1)%25==0: print(f"processed {i+1}/{len(signal_dates)} signal dates",flush=True)
    if failed>len(signal_dates)//10:
        raise RuntimeError(f"V1/V2 failed on {failed} of {len(signal_dates)} signal dates; no report written")
    # Final 20% of signal dates is the untouched OOS period; earlier dates are development.
    cut=int(len(signal_dates)*.8); oos_start=pd.Timestamp(signal_dates[cut])
    output={}
    for key,trades in records.items():
        development=[t for t in trades if pd.Timestamp(t["signal_date"])<oos_start]
        oos=[t for t in trades if pd.Timestamp(t["signal_date"])>=oos_start]
        output[key]={"all":_stats(trades),"development":_stats(development),"out_of_sample":_stats(oos),
                     "trades":trades}
    # Chronological, non-overlapping test folds; the strategy rules are fixed, not fitted on these folds.
    folds=[]; block=max(1,len(signal_dates)//5)
    for fold_no in range(1,5):
        lo=fold_no*block; hi=len(signal_dates) if fold_no==4 else min(len(signal_dates),(fold_no+1)*block)
        if lo>=hi: continue
        fold_start=pd.Timestamp(signal_dates[lo]); fold_end=pd.Timestamp(signal_dates[hi-1])
        folds.append({"fold":fold_no,"test_from":str(fold_start.date()),"test_to":str(fold_end.date()),
                      "results":{k:_stats([t for t in trades if fold_start<=pd.Timestamp(t["signal_date"])<=fold_end])
                                 for k,trades in records.items()}})
    return {"label":"V1/V2/V3 common-assumption research comparison; not actual trading",
      "from":str(pd.Timestamp(signal_dates[0]).date()),"to":str(pd.Timestamp(signal_dates[-1]).date()),
      "signal_dates":len(signal_dates),"walk_forward":{"development_fraction":.8,"oos_fraction":.2,
      "oos_start":str(oos_start.date()),"signal_step_sessions":SIGNAL_STEP,"folds":folds,
      "method":"Chronological expanding-history research with four non-overlapping forward test folds; no parameter fitting on OOS."},
      "assumptions":{"entry":"next session open","initial_stop":"1.5 x ATR(14)","target":"2R",
      "time_exit_sessions":MAX_HOLD,"slippage_per_side_pct":SLIPPAGE_PER_SIDE*100,
      "round_trip_transaction_cost_pct":ROUND_TRIP_COST*100,"position_risk_pct":.5,
      "drawdown":"sequential equal-risk trade-series drawdown; not portfolio-level drawdown",
      "historical_fundamentals":"Neutral 5/10 score used; no point-in-time fundamentals archive was supplied, so current fundamentals are never backfilled into historical dates.",
      "sector_membership":"Uses the supplied sectors.csv mapping for all dates; point-in-time historical sector membership is not available."},
      "results":output,"v2_audit":audit_existing_swing_report(Path("public/data/swing_backtest.json"))}


def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--years",type=int,default=5); ap.add_argument("--cache",default="data")
    ap.add_argument("--sectors",default="sectors.csv"); ap.add_argument("--fundamentals",default="public/data/fundamentals.json")
    ap.add_argument("--offline",action="store_true"); ap.add_argument("--out",default="public/data/v3_backtest.json"); a=ap.parse_args()
    end=datetime.now(ns.IST).date(); hist=ns.load_history(Path(a.cache),end,calendar_days=365*a.years+500,offline=a.offline)
    sd=ns.load_sectors(Path(a.sectors)); sectors=dict(zip(sd.symbol.astype(str),sd.sector.astype(str)))
    fp=Path(a.fundamentals); fundamentals=json.loads(fp.read_text()) if fp.exists() else {}
    result=run(hist,sectors,fundamentals,a.years); out=Path(a.out); out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,allow_nan=False,separators=(",",":")))
    for name,r in result["results"].items(): print(name,"OOS",r["out_of_sample"])

if __name__=="__main__": main()
