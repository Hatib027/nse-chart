# V4 Risk Analysis

Generated 2026-12-26T18:42:11+05:30 · config `cab77575903a` · data to 2026-12-24


## Limits

| Setting | Value |
|---|---|
| capital | 16000.0 |
| risk_pct | 0.005 |
| max_risk_rs | 80.0 |
| max_position_pct | 0.2 |
| max_sector_pct | 0.3 |
| max_positions | 5 |
| max_open_risk_pct | 0.025 |
| max_correlation | 0.7 |
| corr_window | 60 |
| max_adtv_pct | 0.01 |

## breakout

Signals skipped by reason: `{"gap": 33, "size": 452, "cash_or_limits": 898, "correlation": 41, "circuit": 1, "no_bar": 0}`

Monte Carlo: `{"horizon_trades": 200, "final_return_pct": {"5": -40.34, "50": -30.44, "95": -18.53}, "max_drawdown_pct": {"5": 21.17, "50": 31.85, "95": 41.06}, "losing_streak": {"5": 8.0, "50": 12.0, "95": 19.0}, "p_drawdown_over": {"5": 1.0, "10": 0.9996, "20": 0.9652}, "p_loss": 1.0, "streak_distribution": {"6": 16, "7": 124, "8": 333, "9": 575, "10": 711, "11": 710, "12": 621, "13": 483, "14": 396, "15": 288, "16": 220, "17": 154, "18": 115, "19": 76, "20": 56, "21": 51, "22": 19, "23": 23, "24": 14, "25": 4, "26": 6, "28": 3, "29": 2}}`

## pullback

Signals skipped by reason: `{"gap": 92, "size": 1587, "cash_or_limits": 7787, "correlation": 11, "circuit": 7, "no_bar": 2}`

Monte Carlo: `{"horizon_trades": 200, "final_return_pct": {"5": -35.04, "50": -24.01, "95": -11.11}, "max_drawdown_pct": {"5": 14.96, "50": 25.73, "95": 36.06}, "losing_streak": {"5": 7.0, "50": 10.0, "95": 16.0}, "p_drawdown_over": {"5": 1.0, "10": 0.9926, "20": 0.8192}, "p_loss": 0.998, "streak_distribution": {"5": 6, "6": 85, "7": 372, "8": 710, "9": 823, "10": 771, "11": 657, "12": 465, "13": 377, "14": 260, "15": 163, "16": 103, "17": 89, "18": 47, "19": 20, "20": 16, "21": 13, "22": 8, "23": 5, "24": 4, "25": 2, "26": 2, "27": 1, "30": 1}}`

## momentum

Signals skipped by reason: `{"gap": 157, "size": 334, "cash_or_limits": 9614, "correlation": 13, "circuit": 13, "no_bar": 14}`

Monte Carlo: `{"horizon_trades": 200, "final_return_pct": {"5": -32.06, "50": -19.46, "95": -3.49}, "max_drawdown_pct": {"5": 11.62, "50": 22.63, "95": 33.56}, "losing_streak": {"5": 9.0, "50": 13.0, "95": 21.0}, "p_drawdown_over": {"5": 1.0, "10": 0.9758, "20": 0.6466}, "p_loss": 0.9774, "streak_distribution": {"6": 6, "7": 31, "8": 142, "9": 333, "10": 555, "11": 645, "12": 609, "13": 580, "14": 486, "15": 382, "16": 349, "17": 234, "18": 179, "19": 125, "20": 78, "21": 73, "22": 48, "23": 38, "24": 28, "25": 26, "26": 18, "27": 11, "28": 8, "29": 2, "30": 6, "31": 3, "32": 2, "33": 1, "34": 1, "37": 1}}`
