import unittest
import numpy as np
import pandas as pd
import swing_engine as s


def bars(close, prev=None, name="AAA"):
    c = np.asarray(close, float); p = np.r_[c[0], c[:-1]] if prev is None else prev
    return pd.DataFrame(dict(symbol=name, date=pd.bdate_range("2021-01-01", periods=len(c)), open=p, high=np.maximum(c, p) * 1.01,
                             low=np.minimum(c, p) * .99, close=c, prev_close=p, qty=1e6, turnover_cr=50.0))


class T(unittest.TestCase):
    c = 100 * np.cumprod(1 + np.random.default_rng(3).normal(.001, .01, 320))

    def test_no_look_ahead(self):
        full, cut = s.indicators(bars(self.c)), s.indicators(bars(self.c[:300]))
        pd.testing.assert_frame_equal(full.iloc[:300], cut)

    def test_split_adjusted(self):
        raw = self.c.copy(); raw[200:] /= 2
        prev = np.r_[raw[0], raw[:-1]]; prev[200] /= 2
        self.assertAlmostEqual(s.indicators(bars(raw, prev)).close.iloc[-1], self.c[-1], places=6)

    def test_single_share_target_closes_full_position(self):
        self.assertEqual(s.target_exit_quantity(1), 1)
        self.assertEqual(s.target_exit_quantity(0), 0)

    def test_multi_share_target_sells_half(self):
        self.assertEqual(s.target_exit_quantity(2), 1)
        self.assertEqual(s.target_exit_quantity(5), 2)

    def test_position_size(self):
        self.assertEqual(s.size(1e6, 1e6, 100, 94, 1, 0, 0, 50), 833)      # 0.5% risk
        self.assertEqual(s.size(1e6, 1e6, 100, 94, 0, 0, 0, 50), 0)        # bearish
        self.assertEqual(s.size(1e6, 1e6, 100, 94, 1, 25000, 0, 50), 0)    # open risk full
        self.assertEqual(s.size(1e6, 1e6, 100, 94, 1, 0, 3e5, 50), 0)      # sector full

    def test_backtest_runs_and_accounts(self):
        rng = np.random.default_rng(5)
        def walk(name, mu):
            return bars(100 * np.cumprod(1 + rng.normal(mu, .012, 600)), name=name)
        h = pd.concat([walk("NIFTYBEES", .0005)] + [walk(f"S{i}", .001) for i in range(40)])
        prep = s.prepare(h)
        trades, curve = s.backtest(prep, {}, {"pullback", "breakout"})
        self.assertTrue(np.isfinite(curve.equity).all())
        self.assertTrue(all(t["entry_date"] <= t["exit_date"] for t in trades))
        s.metrics(trades, curve, prep[1].close)


if __name__ == "__main__":
    unittest.main()
