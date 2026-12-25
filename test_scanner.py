import unittest
import numpy as np
import pandas as pd

import nse_scanner as ns


class MarketBreadthTests(unittest.TestCase):
    def make_history(self):
        dates = pd.bdate_range("2026-01-01", periods=60)
        rows = []
        # A rises consistently and ends above its EMA50.
        a = np.linspace(100, 130, len(dates))
        # B falls consistently and ends below its EMA50.
        b = np.linspace(130, 100, len(dates))
        # C has insufficient history and must not enter the denominator.
        for symbol, values in (("A", a), ("B", b)):
            for i, (day, close) in enumerate(zip(dates, values)):
                prev = values[i - 1] if i else close
                rows.append(dict(symbol=symbol, date=day, close=close, prev_close=prev))
        rows.append(dict(symbol="C", date=dates[-1], close=100, prev_close=100))
        return pd.DataFrame(rows)

    def test_market_breadth_uses_full_eligible_universe(self):
        hist = self.make_history()
        self.assertAlmostEqual(ns.market_breadth_of(hist), 50.0)

    def test_market_breadth_requires_current_session_bar(self):
        hist = self.make_history()
        hist = hist[~((hist.symbol == "B") & (hist.date == hist.date.max()))]
        # B is stale and excluded; A is the only eligible symbol with an as-of bar.
        self.assertAlmostEqual(ns.market_breadth_of(hist), 100.0)


if __name__ == "__main__":
    unittest.main()
