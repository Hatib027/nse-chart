"""Part A regression tests. Run: python -m unittest test_v3 -v   (synthetic data only, no network)."""
import io, shutil, tempfile, unittest
from pathlib import Path
import numpy as np
import pandas as pd
import nse_scanner as ns
import v3_engine as v3
import v3_variants as vv


def make_hist(n_days=330, n_stocks=36, seed=3, split_at=None, drift=.0009, last_day=None):
    """Synthetic bhavcopy history: NIFTYBEES plus stocks in 6 sectors; optional 2:1 split on stock S00."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end=last_day or "2026-12-24", periods=n_days)
    rows, sectors = [], {}
    for k, sym in enumerate(["NIFTYBEES"] + [f"S{i:02d}" for i in range(n_stocks)]):
        base = 280 if sym == "NIFTYBEES" else rng.uniform(80, 900)
        mu = drift * (0.8 if sym == "NIFTYBEES" else rng.uniform(.3, 1.6))
        ret = rng.normal(mu, .011, n_days)
        close = base * np.cumprod(1 + ret)
        prev = np.r_[close[0], close[:-1]].copy()
        if split_at is not None and sym == "S00":
            close = close.copy(); close[split_at:] = close[split_at:] / 2; prev = np.r_[close[0], close[:-1]].copy()
            prev[split_at] = close[split_at - 1] / 2          # NSE publishes the split-adjusted previous close
        op = prev * (1 + rng.normal(0, .004, n_days))
        hi = np.maximum(op, close) * (1 + rng.uniform(0, .012, n_days)); lo = np.minimum(op, close) * (1 - rng.uniform(0, .012, n_days))
        qty = rng.uniform(1.0e6, 3.0e6, n_days)
        for i, d in enumerate(dates):
            rows.append(dict(symbol=sym, date=d, open=op[i], high=hi[i], low=lo[i], close=close[i], prev_close=prev[i],
                             qty=qty[i], turnover_cr=qty[i] * close[i] / 1e7, trades=5000, deliv_qty=qty[i] / 2, deliv_per=50.0))
        if sym != "NIFTYBEES": sectors[sym] = ["Bank", "IT", "Auto", "Pharma", "FMCG", "Metal"][k % 6]
    return pd.DataFrame(rows), sectors


class A1PriceScale(unittest.TestCase):
    def test_traded_price_is_shown_whatever_the_window_start(self):
        hist, sec = make_hist(n_days=330, split_at=260)
        raw_last = hist[hist.date == hist.date.max()].set_index("symbol").close
        for start in (0, 40, 90):                         # different first bars => different adjusted scale
            h = hist[hist.date >= sorted(hist.date.unique())[start]]
            res = v3.analyze(h, sec, {}, 16000)
            for r in res["candidates"]:
                self.assertAlmostEqual(r["close"], raw_last[r["symbol"]], places=2, msg=f"{r['symbol']} start={start}")
                self.assertAlmostEqual(r["entry_low"], r["close"], places=2)
                self.assertLess(r["entry_high"] - r["entry_low"], .25 * r["atr"] + .01)

    def test_unconverted_adjusted_prices_do_differ(self):
        """Documents the original bug: adjusted-scale prices are not traded prices when a prev_close adjustment exists."""
        hist, sec = make_hist(split_at=260)
        data = {s: v3.indicators(g) for s, g in hist.groupby("symbol")}
        last = data["S00"].iloc[-1]
        raw = hist[(hist.symbol == "S00")].close.iloc[-1]
        self.assertGreater(abs(last.close / raw - 1), .2)                           # adjusted scale != traded price
        self.assertAlmostEqual(v3._market_prices(last).close, raw, places=6)         # the display conversion fixes it

    def test_file_with_other_trade_date_is_rejected(self):
        csv = b"SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, CLOSE_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\nAAA, EQ, 24-Dec-2026, 10, 10, 11, 9, 10.5, 100, 5, 10, 50, 50\n"
        self.assertEqual(len(ns.parse_bhav(csv, pd.Timestamp("2026-12-24").date())), 1)
        with self.assertRaises(ns.WrongDateFile):                                   # the Christmas 'session'
            ns.parse_bhav(csv, pd.Timestamp("2026-12-25").date())

    def test_missing_session_is_detected_but_holiday_is_not(self):
        hist, _ = make_hist(n_days=60)
        days = sorted(hist.date.unique())
        self.assertEqual(ns.find_missing_sessions(hist), [])                         # clean history
        gap = hist[hist.date != days[30]]                                            # a real session dropped from the cache
        found = ns.find_missing_sessions(gap)
        self.assertEqual([(a, b) for a, b, _ in found], [(pd.Timestamp(days[29]), pd.Timestamp(days[31]))])

    def test_recent_no_data_markers_are_rechecked_but_old_holidays_are_trusted(self):
        import urllib.error
        tmp = Path(tempfile.mkdtemp()); end = pd.Timestamp("2026-12-24").date()
        csv = ("SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, CLOSE_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, "
               "NO_OF_TRADES, DELIV_QTY, DELIV_PER\nAAA, EQ, 24-Dec-2026, 10, 10, 11, 9, 10.5, 100, 5, 10, 50, 50\n")
        (tmp / "20261224.csv").write_text(csv)
        (tmp / "20261222.none").write_text("holiday")        # 2 days old: could be a transient 404, must be re-checked
        (tmp / "20261120.none").write_text("holiday")        # 34 days old: a real holiday, trusted
        asked = []
        def fake_get(url, **k):
            asked.append(url); raise urllib.error.HTTPError(url, 404, "nf", None, None)
        orig = ns.http_get; ns.http_get = fake_get
        try: ns.load_history(tmp, end, calendar_days=40, polite_sleep=0)
        finally: ns.http_get = orig; shutil.rmtree(tmp)
        self.assertTrue(any("22122026" in u for u in asked), "recent marker must be re-checked")
        self.assertFalse(any("20112026" in u for u in asked), "old holiday marker must be trusted")


class A2SameBar(unittest.TestCase):
    def test_reasons_and_levels_come_from_the_same_row(self):
        hist, sec = make_hist(seed=5)
        res = v3.analyze(hist, sec, {}, 16000)
        self.assertTrue(res["candidates"])
        for r in res["candidates"]:
            above = f"Close {r['close']:.2f} above EMA20 {r['ema20']:.2f}"
            self.assertEqual(any(x.startswith("Close ") for x in r["bullish_reasons"]), r["close"] > r["ema20"], r["symbol"])
            if r["close"] > r["ema20"]:
                self.assertIn(above, r["bullish_reasons"])
            self.assertEqual(r["entry_low"], r["close"])
            self.assertEqual(r["signal_date"], res["asof"])


class A3TrendStrength(unittest.TestCase):
    def row(self, adx, pdi, mdi):
        return pd.Series(dict(close=110., ema9=108., ema20=105., ema50=100., ema200=90., rsi=60., adx=adx, pdi=pdi, mdi=mdi, atr=2.,
                              volx=1.6, turn20=50., macd_hist=.4, prior_high20=108., low=107., open=108., bars_since_breakout=np.nan,
                              last_breakout_level=np.nan))

    def test_siemens_case_adx_19_9_is_not_trend_strength(self):
        setup, confirmed, reasons, risks, _ = v3._stock_setup(self.row(19.9, 25, 15))
        self.assertFalse(confirmed)
        self.assertFalse(any("confirmed" in r and "ADX" in r for r in reasons))
        self.assertTrue(any("below 20" in r for r in risks))

    def test_minus_di_above_plus_di_is_not_confirmed(self):
        _, confirmed, _, risks, _ = v3._stock_setup(self.row(30, 15, 25))
        self.assertFalse(confirmed); self.assertTrue(any("-DI" in r for r in risks))

    def test_adx_20_with_plus_di_above_is_confirmed(self):
        setup, confirmed, reasons, _, _ = v3._stock_setup(self.row(20.0, 25, 15))
        self.assertEqual(setup, "BREAKOUT"); self.assertTrue(confirmed)
        self.assertTrue(any("trend strength confirmed" in r for r in reasons))


class A4A6A7Outputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        hist, sec = make_hist(seed=11, n_stocks=60)
        cls.res = v3.analyze(hist, sec, {}, 16000, ); cls.rows = cls.res["candidates"]

    def test_below_cutoff_is_labelled_ineligible(self):
        low = [r for r in self.rows if r["score"] < 65]
        self.assertTrue(low, "fixture must contain a sub-65 score")
        for r in self.rows:
            self.assertEqual(r["eligible"], r["eligibility"] == "ELIGIBLE")
            if r["score"] < 65:
                self.assertFalse(r["eligible"]); self.assertEqual(r["eligibility"], "INELIGIBLE")
                self.assertTrue(any("below the 65 cutoff" in x for x in r["ineligible_reasons"]))
        self.assertEqual(self.res["eligible_count"], sum(r["eligible"] for r in self.rows) if len(self.rows) == self.res["candidate_count"] else self.res["eligible_count"])
        self.assertEqual(self.res["eligible_count"] + self.res["watchlist_count"], self.res["candidate_count"])

    def test_eligible_rows_sort_before_ineligible(self):
        flags = [r["eligible"] for r in self.rows if r["status"] != "READY"]
        self.assertEqual(flags, sorted(flags, reverse=True))

    def test_risk_reward_matches_levels(self):
        for r in self.rows:
            rr = (r["target2"] - r["entry"]) / (r["entry"] - r["stop"])
            self.assertAlmostEqual(r["risk_reward"], rr, delta=.03, msg=r["symbol"])
            self.assertLessEqual(r["risk_reward_at_zone_high"], r["risk_reward"] + 1e-9)
            self.assertIn("room_to_resistance_r", r)

    def test_zero_quantity_always_has_a_reason(self):
        for r in self.rows:
            if r["quantity"] == 0:
                self.assertTrue(r["quantity_note"], r["symbol"])
            if r["status"] == "WAIT":
                self.assertEqual(r["quantity"], 0); self.assertTrue(r["quantity_note"].startswith("WAIT"))

    def test_quantity_plan_cases(self):
        q = v3._quantity_plan
        self.assertEqual(q(16000, 295.3, 12.3, 340, True, [])[:2], (6, 6))                      # BANKBARODA-like, READY
        qty, planned, note = q(16000, 3735.5, 157.0, 143, True, [])                             # SIEMENS-like: 1 share > 20% cap
        self.assertEqual((qty, planned), (0, 0)); self.assertIn("position cap", note)
        qty, planned, note = q(16000, 295.3, 12.3, 340, False, ["market regime is Sideways, not Bullish"])
        self.assertEqual((qty, planned), (0, 6)); self.assertIn("would be 6 shares", note)

    def test_funnel_is_monotonic_and_consistent(self):
        f = self.res["funnel"]["passed"]
        vals = [f[k] for k in v3.FUNNEL_STAGES]
        self.assertEqual(vals, sorted(vals, reverse=True))
        self.assertEqual(f["regime_bullish_ready"], sum(r["status"] == "READY" for r in self.rows))
        self.assertEqual(sum(self.res["funnel"]["removed_by"].values()), f["universe"] - f["regime_bullish_ready"])


class A5Sectors(unittest.TestCase):
    def test_overrides_fix_known_mappings(self):
        sec = ns.load_sectors(Path("sectors.csv")).set_index("symbol").sector
        self.assertEqual(sec["BANKBARODA"], "PSU Bank")
        self.assertEqual(sec["SBIN"], "PSU Bank")
        self.assertEqual(sec["SIEMENS"], "Capital Goods")
        self.assertEqual(sec["HDFCBANK"], "Bank")                                           # private bank stays
        self.assertFalse(ns.load_sectors(Path("sectors.csv")).symbol.duplicated().any())

    def test_override_wins_and_is_applied_once(self):
        base = pd.DataFrame(dict(symbol=["A", "B"], sector=["Bank", "Energy"]))
        tmp = Path(tempfile.mkdtemp()) / "o.csv"; tmp.write_text("symbol,sector\nA,PSU Bank\n")
        out = ns.apply_sector_overrides(base, tmp).set_index("symbol").sector
        self.assertEqual(out.to_dict(), {"A": "PSU Bank", "B": "Energy"})


class EligibilitySplit(unittest.TestCase):
    def test_no_score_below_65_in_eligible_list(self):
        below = 0
        for seed in range(6):
            hist, sec = make_hist(seed=seed)
            res = v3.analyze(hist, sec, {}, 16000)
            for r in res["eligible_candidates"]:
                self.assertGreaterEqual(r["score"], 65, r["symbol"])
                self.assertTrue(r["eligible"])
            for r in res["watchlist"]:
                self.assertFalse(r["eligible"])
                below += r["score"] < 65
        self.assertGreater(below, 0, "the data must include stocks under the cutoff, or this test proves nothing")


class ExitVariants(unittest.TestCase):
    def frame(self, bars):
        d = pd.DataFrame(bars, columns=["open", "high", "low", "close", "ema20"], index=pd.bdate_range("2024-01-01", periods=len(bars)))
        d["atr"] = 2.0
        return d

    def test_close_below_ema20_exits_trailing_variant(self):
        d = self.frame([(100, 101, 99, 100, 95), (100, 102, 99, 101, 96), (101, 102, 99, 98, 99)])
        t = vv.simulate(d, d.index[0], 2.0, vv.VARIANTS["B"])
        self.assertEqual((t["reason"], t["holding_days"]), ("EMA20", 2))

    def test_chandelier_stop_ratchets_up(self):
        d = self.frame([(100, 101, 99, 100, 90), (100, 110, 99, 109, 91), (108, 109, 105, 107, 92)])
        t = vv.simulate(d, d.index[0], 2.0, vv.VARIANTS["B"])
        self.assertEqual((t["reason"], t["holding_days"]), ("STOP", 2))       # 110 - 2*2 = 106
        self.assertGreater(t["r"], 0)

    def test_no_data_after_development_end(self):
        dates = np.array(pd.bdate_range(end=vv.DEV_END, periods=1400))
        _, days = vv.signal_grid(dates)
        i = int(np.searchsorted(dates, np.datetime64(days[-1])))
        self.assertGreaterEqual(len(dates) - 1 - i, vv.LAST_HOLD)


if __name__ == "__main__":
    unittest.main()


class A8Funnel(unittest.TestCase):
    def test_monthly_funnel_runs_and_counts_are_consistent(self):
        import v3_funnel
        hist, sec = make_hist(n_days=420, n_stocks=40, seed=2)
        prepared = {s: v3.indicators(g) for s, g in hist.groupby("symbol")}
        days = list(prepared["NIFTYBEES"].index)[250:-5:5]
        rep = v3_funnel.funnel_by_month(prepared, sec, days)
        self.assertTrue(rep)
        self.assertEqual(sum(r["signal_dates"] for r in rep), len(days))
        for r in rep:
            vals = [r[s] for s in v3.FUNNEL_STAGES]
            self.assertEqual(vals, sorted(vals, reverse=True), r["month"])
            self.assertEqual(sum(r["regime_days"].values()), r["signal_dates"])
        self.assertIn("| Month |", v3_funnel.markdown(rep))
