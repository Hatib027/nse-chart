"""Fetch fundamentals from Yahoo Finance into public/data/fundamentals.json. Never fails the workflow."""
import csv, json, math, re, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yfinance as yf

OUT = Path("public/data/fundamentals.json")
MAX_AGE, BUDGET, PAUSE = timedelta(days=7), 8 * 60, 1.5
FX = {}


def symbols():
    out = [s.strip().upper() for s in Path("watch_symbols.txt").read_text().splitlines() if s.strip() and not s.startswith("#")]
    for f in ["public/top5_overall.csv", "public/potential_top5.csv", "public/safe.csv", "public/swing.csv", "sectors.csv"]:
        if Path(f).exists():
            with open(f, newline="", encoding="utf-8-sig") as h:
                out += [r["symbol"].strip().upper() for r in csv.DictReader(h) if r.get("symbol")]
    return list(dict.fromkeys(out))


def num(x):
    try:
        x = float(x)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def row(table_of, name):
    """Annual statement row, oldest first; empty if Yahoo has none."""
    try:
        s = table_of().loc[name].dropna().sort_index()
        return [float(v) for v in s]
    except Exception:
        return []


def rupees(currency):
    if currency in (None, "INR"):
        return 1.0
    if currency not in FX:
        FX[currency] = num(yf.Ticker(f"{currency}INR=X").history(period="5d")["Close"].iloc[-1])
    return FX[currency]


def fetch(sym):
    t = yf.Ticker(f"{sym}.NS")
    i = t.info or {}
    if not i.get("sector") and not i.get("marketCap"):
        raise ValueError("no data")
    sector, industry = i.get("sector"), i.get("industry")
    financial = sector == "Financial Services" and (not industry or bool(re.search("bank|credit|mortgage|insurance|conglomerate", industry, re.I)))
    rate = rupees(i.get("financialCurrency"))       # some companies report in USD
    shares = num(i.get("sharesOutstanding"))
    fcf = num(i.get("freeCashflow"))
    if fcf is None and not financial:
        hist = row(lambda: t.cashflow, "Free Cash Flow")
        fcf = hist[-1] if hist else None
    fcf = fcf * rate if fcf is not None and rate else None
    profit = row(lambda: t.income_stmt, "Net Income")
    steady = None
    if len(profit) >= 3:
        falls = sum(b < a for a, b in zip(profit, profit[1:]))
        steady = "Yes" if min(profit) > 0 and profit[-1] > profit[0] and falls <= 1 else "No"
    pct = lambda k: None if num(i.get(k)) is None else round(num(i[k]) * 100, 2)
    roe = pct("returnOnEquity")
    book, earned = num(i.get("bookValue")), num(i.get("netIncomeToCommon"))
    if roe is None and book and book > 0 and shares and earned is not None and rate:
        roe = round(100 * earned * rate / (book * shares), 2)
    de = num(i.get("debtToEquity"))
    return dict(
        roe=roe, debtToEquity=None if de is None else round(de / 100, 3), netMargin=pct("profitMargins"),
        freeCashflow=None if fcf is None else round(fcf / 1e7, 2), sharesOutstanding=shares,
        fcfPerShare=round(fcf / shares, 2) if fcf is not None and shares else None,
        revenueGrowth=pct("revenueGrowth"), earningsGrowth=pct("earningsGrowth"),
        consistentGrowth=steady, profitYears=len(profit), sector=sector, industry=industry, financial=financial)


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    now = datetime.now(timezone.utc)
    old = lambda s: not data.get(s, {}).get("lastUpdated") or now - datetime.fromisoformat(data[s]["lastUpdated"]) > MAX_AGE
    # never-tried first, then longest since last try; ties keep the priority order above
    queue = sorted([s for s in symbols() if old(s)], key=lambda s: data.get(s, {}).get("lastAttempt", ""))
    start, fails, done = time.time(), 0, 0
    save = lambda: OUT.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True))
    for sym in queue:
        if time.time() - start > BUDGET or fails >= 10:     # 10 in a row usually means Yahoo is rate limiting
            break
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            data[sym] = {**fetch(sym), "lastUpdated": stamp, "lastAttempt": stamp}
            fails, done = 0, done + 1
        except Exception as e:
            data[sym] = {**data.get(sym, {}), "lastAttempt": stamp}      # keep older figures
            fails += 1
            print(f"skip {sym}: {e}")
        if done % 20 == 0:
            save()
        time.sleep(PAUSE)
    save()
    print(f"fundamentals: {done} updated, {len(queue) - done} still pending")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"fundamentals skipped: {e}")
