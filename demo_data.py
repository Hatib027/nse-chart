"""Synthetic NSE bhavcopy generator (same columns as sec_bhavdata_full) for offline testing."""
from datetime import date, timedelta
from pathlib import Path
import numpy as np
import pandas as pd

LAST_DAY = date(2026, 12, 18)
SECTORS = {"IT": 14, "Bank": 12, "Auto": 12, "Pharma": 12, "FMCG": 10, "Metal": 12,
           "Realty": 10, "Energy": 10, "Media": 8, "Fin Services": 12}
# sector drift per day (planted trends) -> Metal & Auto hot, Media weak
DRIFT = {"Metal": .0030, "Auto": .0022, "Bank": .0008, "IT": .0002, "Pharma": .0005, "FMCG": -.0001,
         "Realty": .0012, "Energy": .0006, "Media": -.0020, "Fin Services": .0009}


def make(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    syms, rows = [], []
    for sec, n in SECTORS.items():
        for i in range(n):
            syms.append((f"{sec[:3].upper()}{i+1:02d}", sec))
    pd.DataFrame(syms, columns=["symbol", "sector"]).to_csv(folder / "sectors.csv", index=False)

    days, d = [], LAST_DAY
    while len(days) < 200:
        if d.weekday() < 5: days.append(d)
        d -= timedelta(days=1)
    days = days[::-1]
    whales = set(rng.choice([s for s, _ in syms], 9, replace=False))
    hypes = set(rng.choice([s for s, _ in syms if s not in whales], 5, replace=False))

    state = {}
    for s, sec in syms:
        state[s] = dict(px=rng.uniform(80, 3000), base=rng.uniform(2e5, 4e6), dl=rng.uniform(40, 60),
                        sec=sec, vol=rng.uniform(.012, .022))
    for k, d in enumerate(days):
        recs = []
        last_phase = k >= len(days) - 6
        for s, sec in syms:
            st = state[s]
            drift = DRIFT[sec] + rng.normal(0, st["vol"])
            volx, dlx, atsx = rng.lognormal(0, .25), 1.0, 1.0
            if s in whales and last_phase:
                drift += .006; volx *= rng.uniform(2.2, 3.5); dlx = 1.35; atsx = 1.8
            if s in hypes and last_phase:
                drift += .012; volx *= rng.uniform(3, 5); dlx = .55
            pc = st["px"]; c = pc * (1 + drift); o = pc * (1 + rng.normal(0, .004))
            hi = max(o, c) * (1 + abs(rng.normal(0, .006))); lo = min(o, c) * (1 - abs(rng.normal(0, .006)))
            if s in whales and last_phase: hi = c * 1.002
            q = int(st["base"] * volx); trades = max(int(q / (60 * atsx) * rng.uniform(.9, 1.1)), 10)
            dper = float(np.clip(st["dl"] * dlx + rng.normal(0, 3), 8, 90))
            recs.append(dict(SYMBOL=s, SERIES="EQ", DATE1=d.strftime("%d-%b-%Y"), PREV_CLOSE=round(pc, 2),
                             OPEN_PRICE=round(o, 2), HIGH_PRICE=round(hi, 2), LOW_PRICE=round(lo, 2),
                             LAST_PRICE=round(c, 2), CLOSE_PRICE=round(c, 2), AVG_PRICE=round((o + c) / 2, 2),
                             TTL_TRD_QNTY=q, TURNOVER_LACS=round(q * c / 1e5, 2), NO_OF_TRADES=trades,
                             DELIV_QTY=int(q * dper / 100), DELIV_PER=round(dper, 2)))
            st["px"] = c
        pd.DataFrame(recs).to_csv(folder / f"{d:%Y%m%d}.csv", index=False)
    deal_rows = [dict(Date=days[-1].strftime("%d-%b-%Y"), Symbol=s, **{"Security Name": s, "Client Name": "DEMO FUND",
                 "Buy/Sell": "BUY", "Quantity Traded": 400000, "Trade Price / Wght. Avg. Price": round(state[s]["px"], 2)})
                 for s in sorted(whales)[:4]]
    pd.DataFrame(deal_rows).to_csv(folder / "deals.csv", index=False)
    return folder
