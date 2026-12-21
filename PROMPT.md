Build/extend an automated NSE end-of-day pipeline (Python + GitHub Actions + Netlify).
- Weekdays ~18:45 IST (13:15 UTC) a workflow runs `nse_scanner.py`; retry at 20:15 IST.
- Download sec_bhavdata_full_DDMMYYYY.csv from nsearchives.nseindia.com (browser User-Agent; 404 = holiday or not published yet, skip it, never fabricate data). Cache files.
- EQ series only. Compute: 21d sector momentum + breadth + flow; whale score (volume x, delivery x, avg trade size x, accumulation days); hype score (volume + 5d move + LOW delivery); trend score (EMA10/20/50, RSI, 1M return); safety checks (ATR%, liquidity, extension, delivery, not hype).
- Top 5 = best stock in each of the top-5 sectors with ATR stop (min of 1.5xATR, 10d low), T1/T2/T3 = 1.5R/2.5R/4R, position size from capital and risk%.
- Write public/latest.json, inject into public/index.html, commit; Netlify redeploys from /public.
