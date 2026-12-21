# NSE Swing Scanner (fully automatic)

Nothing to upload. A GitHub Actions bot runs every weekday evening (18:00, 18:45, 20:15, 22:00 IST — later runs are retries
if NSE hasn't published yet), downloads the NSE bhavcopy (price + volume + delivery) and bulk/block deals, scores everything,
backtests the rules on past data, and commits `public/latest.json` + `public/index.html`. Netlify (or GitHub Pages) redeploys.

## Output (dashboard tabs)
- **Top 5 overall** – best 5 in the whole market (max 2 per sector) with entry / stop / T1-T3 / qty.
- **Sector leaders** – best stock in each of the top-5 sectors.
- **Top 5 per sector** – 5 best non-hype stocks in *every* sector.
- Swing, Safe, Whale (incl. real bulk/block-deal net buying), Hype, Leaders.
- **Track record** panel – walk-forward backtest of the same rules on the last ~120 sessions vs buying every liquid stock.

## One-time setup
1. Push this folder to a GitHub repo. Settings → Actions → General → Workflow permissions: *Read and write*.
2. Actions tab → **nse-eod-sync** → *Run workflow* once (first run downloads ~230 days of bhavcopy, ~5-10 min).
3. Netlify → Import from Git → publish dir `public` (already in `netlify.toml`). Or enable GitHub Pages on `/public`.

## Local
`pip install -r requirements.txt` · `python nse_scanner.py` (live) · `python nse_scanner.py --demo` (offline test)
Flags: `--account` (16000), `--max-risk-pct` (1.5), `--slippage-pct` (0.10), `--hold`, `--bt-days`, `--no-backtest`, `--no-deals`.

## Notes
- "Whale" is inferred from volume/delivery/trade-size footprints plus bulk/block deals; NSE only serves the latest day's
  deal file, so the bot archives it daily and history builds up over time (the backtest does not use deals).
- If NSE blocks GitHub's IPs (possible), runs will log HTTP errors and keep the previous data; run locally on a cron instead:
  `15 18 * * 1-5 cd /path/nse_swing && python nse_scanner.py --out public && python build_site.py`.
- Not investment advice.
