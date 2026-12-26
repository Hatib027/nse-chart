"""Synthetic data only, no network. python -m unittest tests_v4.test_v4 -v"""
import copy, hashlib, json, tempfile, unittest, urllib.error
from pathlib import Path
import numpy as np
import pandas as pd
import nse_scanner as ns
from v4 import config as C, data as D, signals as S, engine as E, stats as T, run as R

NO_ACTIONS = D.load_actions()
P = dict(C.STRATEGIES["breakout"], stop_atr=1.0, reward_r=2.0, exit_ema=None, max_hold=5)


def market(n=900, stocks=30, seed=1):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=n)
    rows, sectors = [], {}
    for k, sym in enumerate(["NIFTYBEES"] + [f"S{i:02d}" for i in range(stocks)]):
        c = 200 * np.cumprod(1 + rng.normal(0.0012, 0.006 if k == 0 else 0.016, n))
        prev = np.r_[c[0], c[:-1]]
        o = prev * (1 + rng.normal(0, 0.003, n))
        h = np.maximum(o, c) * (1 + rng.uniform(0, 0.012, n)); l = np.minimum(o, c) * (1 - rng.uniform(0, 0.012, n))
        q = rng.lognormal(14, 0.5, n)
        rows.append(pd.DataFrame(dict(symbol=sym, date=dates, open=o, high=h, low=l, close=c, prev_close=prev,
                                      qty=q, turnover_cr=q * c / 1e7)))
        if k: sectors[sym] = ["Bank", "IT", "Auto"][k % 3]
    return pd.concat(rows, ignore_index=True), sectors


def stub(bars, atr=2.0, factor=1.0):
    """A one-symbol prep with hand-written bars (open, high, low, close)."""
    cal = pd.bdate_range("2025-01-01", periods=len(bars))
    d = pd.DataFrame(bars, columns=["open", "high", "low", "close"], index=cal, dtype=float)
    d["atr"], d["ema20"], d["ema50"], d["jump"] = atr, 0.0, 0.0, False
    sig = dict(symbol="A", sector="IT", regime="BULLISH", score=1.0, atr=atr, close=float(d.close.iloc[0]),
               factor=factor, turn=100.0)
    return dict(data={"A": d}, cal=cal), {cal[0]: [sig]}


def one(bars, **kw):
    prep, sigs = stub(bars)
    res = E.simulate(prep, sigs, kw.pop("p", P), costs=dict(slippage=0.0), **kw)
    return res


class Data(unittest.TestCase):
    def frame(self):
        d = pd.bdate_range("2026-01-12", periods=4)
        return pd.DataFrame(dict(symbol="K", date=d, open=[2000, 2010, 402, 405], high=[2020, 2030, 410, 412],
                                 low=[1990, 2000, 398, 400], close=[2000, 2010, 405, 408], qty=1e6, turnover_cr=200.0))

    def test_split_from_table_is_applied(self):
        g = self.frame()
        a = pd.DataFrame(dict(symbol=["K"], ex_date=[g.date[2]], ratio=[5.0]))
        out, ev = D.adjust(g, a)
        self.assertTrue(ev[0]["applied"])
        self.assertAlmostEqual(out.close.iloc[2], 2025.0)
        self.assertFalse(out.jump.any())

    def test_unlisted_split_is_flagged_not_guessed(self):
        out, ev = D.adjust(self.frame(), NO_ACTIONS)
        self.assertEqual(out.close.iloc[2], 405)
        self.assertTrue(out.jump.iloc[2])

    def test_table_that_disagrees_with_prices_is_rejected(self):
        g = self.frame()
        _, ev = D.adjust(g, pd.DataFrame(dict(symbol=["K"], ex_date=[g.date[2]], ratio=[2.0])))
        self.assertFalse(ev[0]["applied"])

    def test_bad_rows_are_dropped_and_counted(self):
        h, _ = market(n=60, stocks=25)
        h.loc[5, "high"] = 1.0; h.loc[6, "qty"] = 0; h.loc[7, "close"] = np.nan
        clean, rep = D.integrity(pd.concat([h, h.iloc[[10]]]))
        self.assertEqual((rep["invalid_ohlc"], rep["invalid_volume"], rep["duplicate_candles"]), (2, 1, 1))
        self.assertEqual(len(clean), len(h) - 3)

    def test_weekend_days_are_requested(self):
        asked = []
        def fake(url, **k):
            asked.append(url); raise urllib.error.HTTPError(url, 404, "", None, None)
        orig, ns.http_get = ns.http_get, fake
        try:
            with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit):
                D.load_history(Path(d), pd.Timestamp("2026-01-31").date(), pd.Timestamp("2026-02-02").date())
        finally:
            ns.http_get = orig
        self.assertTrue(any("01022026" in u for u in asked))     # Sunday budget session


class Signals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hist, cls.sec = market()
        cls.prep = S.prepare(cls.hist, NO_ACTIONS, cls.sec)

    def test_indicator_values(self):
        d = self.prep["data"]["S00"]
        self.assertAlmostEqual(d.ema20.iloc[-1], d.close.ewm(span=20, adjust=False).mean().iloc[-1])
        self.assertTrue(d.rsi.dropna().between(0, 100).all() and d.adx.dropna().between(0, 100).all())
        self.assertTrue(d.atr.iloc[:13].isna().all() and d.atr.iloc[13:].notna().all())      # warm-up

    def test_no_look_ahead_anywhere(self):
        """Removing the future must not change anything already known: universe, regime, ranks or signals."""
        cut = self.prep["cal"][700]
        early = S.prepare(self.hist[self.hist.date <= cut], NO_ACTIONS, self.sec)
        for key in ("member", "market", "rs_pct", "sector_rank"):
            pd.testing.assert_frame_equal(self.prep[key].loc[:cut], early[key], check_dtype=False)
        total = 0
        for name, p in C.STRATEGIES.items():
            full = {k: v for k, v in S.signals(self.prep, name, p, gated=False).items() if k <= cut}
            self.assertEqual(full, S.signals(early, name, p, gated=False), name)
            total += len(full)
        self.assertGreater(total, 0, "fixture produced no signals, so the test proved nothing")

    def test_regime_gate(self):
        for name, p in C.STRATEGIES.items():
            for rows in S.signals(self.prep, name, p).values():
                self.assertTrue(all(c["regime"] in p["regimes"] for c in rows))


class Execution(unittest.TestCase):
    base = (100, 101, 99, 100)

    def test_entry_is_next_open(self):
        t = one([self.base, (101, 102, 100.5, 101), (101, 106, 101, 105)])["trades"][0]
        self.assertEqual((t["entry"], t["why"], t["exit"]), (101, "target", 105))

    def test_stop_wins_same_candle(self):
        self.assertEqual(one([self.base, (100, 110, 90, 100)])["trades"][0]["why"], "stop")

    def test_gap_through_stop_fills_at_open(self):
        t = one([self.base, (100, 101, 99, 100), (95, 96, 94, 95)])["trades"][0]
        self.assertEqual(t["exit"], 95)

    def test_gap_up_is_not_chased(self):
        res = one([self.base, (103, 104, 102, 103)])
        self.assertEqual((res["skipped"]["gap"], res["trades"]), (1, []))

    def test_locked_upper_circuit_gives_no_fill(self):
        self.assertEqual(one([self.base, (102, 102, 102, 102)])["skipped"]["circuit"], 1)

    def test_locked_lower_circuit_cannot_be_sold(self):
        t = one([self.base, (100, 101, 99, 100), (90, 90, 90, 90), (85, 86, 84, 85)])["trades"][0]
        self.assertEqual(t["exit"], 85)

    def test_time_exit_at_next_open(self):
        t = one([self.base] * 9)["trades"][0]
        self.assertEqual((t["why"], t["held"]), ("time", 6))

    def test_costs(self):
        k = C.COSTS
        self.assertAlmostEqual(E.buy_charges(10000, k), 10 + 1.5 + 0.317 * 1.18)
        self.assertAlmostEqual(E.sell_charges(10000, k), 10 + 0.317 * 1.18 + 15.34)
        t = one([self.base] * 9)["trades"][0]
        self.assertLess(t["pnl"], -15)
        self.assertAlmostEqual(t["gross_r"], 0.0)

    def test_sizing(self):
        pf = C.PORTFOLIO
        self.assertEqual(E.size(16000, 16000, 100, 94, 50, 0, 0, pf), 13)        # ₹80 / ₹6
        self.assertEqual(E.size(16000, 16000, 1000, 900, 50, 0, 0, pf), 0)       # one share risks ₹100
        self.assertEqual(E.size(16000, 16000, 4000, 3990, 50, 0, 0, pf), 0)      # one share above 20% cap
        self.assertEqual(E.size(16000, 50, 100, 94, 50, 0, 0, pf), 0)            # no cash
        self.assertEqual(E.size(16000, 16000, 100, 94, 50, 400, 0, pf), 0)       # open risk full
        self.assertEqual(E.size(16000, 16000, 100, 94, 50, 0, 4800, pf), 0)      # sector full
        self.assertEqual(E.size(32000, 32000, 100, 92, 50, 0, 0, pf), 10)        # ₹80 ceiling even as equity grows

    def test_split_during_a_trade_changes_nothing(self):
        prep, sigs = stub([(500, 505, 495, 500)] * 9, atr=10.0, factor=5.0)     # adjusted 500 = traded 100
        t = E.simulate(prep, sigs, P, costs=dict(slippage=0.0))["trades"][0]
        self.assertEqual((t["entry"], t["qty"]), (100, 32))             # 20% cap at the traded price


class Portfolio(unittest.TestCase):
    def test_limits_hold_and_runs_are_reproducible(self):
        hist, sec = market(seed=4)
        prep = S.prepare(hist, NO_ACTIONS, sec)
        p = C.STRATEGIES["momentum"]
        sigs = S.signals(prep, "momentum", p, gated=False)
        a, b = E.simulate(prep, sigs, p), E.simulate(prep, sigs, p)
        self.assertEqual(a["trades"], b["trades"])
        self.assertGreater(len(a["trades"]), 0)
        events = []
        for t in a["trades"]:
            self.assertLessEqual(t["risk_rs"], 80.001)
            self.assertGreater(t["entry_date"], t["signal_date"])
            events += [(t["entry_date"], 1), (t["exit_date"], -1)]
        self.assertLessEqual(max(np.cumsum([e for _, e in sorted(events, key=lambda x: (x[0], -x[1]))])), 10)
        closed = 16000 + sum(t["pnl"] for t in a["trades"])
        if not a["open"]: self.assertAlmostEqual(closed, a["curve"].equity.iloc[-1], places=6)
        self.assertTrue((a["curve"].invested <= a["curve"].equity + 1e-6).all())      # no leverage


class Research(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        hist, cls.sec = market(n=1200, seed=2)
        cls.hist = hist
        cls.prep = S.prepare(hist, NO_ACTIONS, cls.sec)

    def test_walk_forward_boundaries(self):
        folds = R.walk_forward(self.prep, "pullback", C.STRATEGIES["pullback"])["folds"]
        self.assertTrue(folds)
        for a, b in zip(folds, folds[1:]):
            self.assertEqual(b["test_from"], a["test_to"] + pd.Timedelta(days=1))

    def test_oos_is_isolated_from_robustness_and_walk_forward(self):
        lock = pd.Timestamp("2026-06-30")
        cut = S.prepare(self.hist[self.hist.date <= lock], NO_ACTIONS, self.sec)
        orig, C.LOCK_DATE = C.LOCK_DATE, "2026-06-30"
        try:
            p = C.STRATEGIES["pullback"]
            self.assertEqual(R.plain(R.walk_forward(self.prep, "pullback", p)), R.plain(R.walk_forward(cut, "pullback", p)))
            self.assertEqual(R.robustness(self.prep, "pullback", p, lock), R.robustness(cut, "pullback", p, lock))
        finally:
            C.LOCK_DATE = orig

    def test_status_rules(self):
        trade = lambda r, i: dict(r=r, pnl=r * 80, gross_r=r, held=5, sector=f"s{i % 5}",
                                  signal_date=pd.Timestamp("2021-01-01") + pd.Timedelta(days=12 * i))
        good = [trade(1.0 if i % 2 else -0.5, i) for i in range(150)]
        self.assertEqual(T.classify([], [], None, None)[0], "RESEARCH")
        self.assertEqual(T.classify(good[:40], [], None, 0.2)[0], "INSUFFICIENT EVIDENCE")
        self.assertEqual(T.classify([trade(-0.1, i) for i in range(150)], [], None, -0.2)[0], "REJECTED")
        self.assertEqual(T.classify(good, [], None, 0.2)[0], "PROMISING")        # never VALIDATED without OOS
        self.assertEqual(T.classify(good, good, T.bootstrap(good, 23), 0.2)[0], "VALIDATED")

    def test_full_output_is_json_safe(self):
        res = R.plain(R.build(self.prep, {}))
        json.dumps(res, allow_nan=False)
        low = R.build(self.prep, dict(action_coverage=0.4, action_unknown_share=0.0))
        self.assertEqual({v["status"] for v in low["strategies"].values()}, {"RESEARCH"})
        self.assertEqual(set(R.reports(res)), {f"V4_{n}.md" for n in (
            "BACKTEST_REPORT", "OOS_VALIDATION", "ROBUSTNESS_REPORT", "DATA_QUALITY_REPORT", "RISK_ANALYSIS")})


class Regression(unittest.TestCase):
    def test_rules_match_the_lock(self):
        self.assertEqual(C.rules_hash(), C.locked_hash(), "rules changed: move LOCK_DATE and update v4/lock.json")

    def test_v1_v2_v3_sources_unchanged(self):
        want = json.loads((Path(__file__).parent / "baseline_hashes.json").read_text())
        for f, h in want.items():
            self.assertEqual(hashlib.sha256(Path(f).read_bytes().replace(b"\r\n", b"\n")).hexdigest(), h,
                             f"{f} changed. If intended, update tests_v4/baseline_hashes.json.")


if __name__ == "__main__":
    unittest.main()
