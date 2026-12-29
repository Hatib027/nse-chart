# V4 Risk Analysis

Generated 2026-12-29T05:47:46+05:30 · config `cab77575903a` · data to 2026-12-28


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

Monte Carlo: `{"horizon_trades": 200, "final_return_pct": {"5": -34.68, "50": -24.06, "95": -11.22}, "max_drawdown_pct": {"5": 15.02, "50": 25.81, "95": 35.72}, "losing_streak": {"5": 7.0, "50": 10.0, "95": 16.0}, "p_drawdown_over": {"5": 1.0, "10": 0.9936, "20": 0.8126}, "p_loss": 0.9972, "streak_distribution": {"5": 4, "6": 106, "7": 373, "8": 645, "9": 899, "10": 779, "11": 671, "12": 452, "13": 353, "14": 246, "15": 166, "16": 98, "17": 68, "18": 45, "19": 37, "20": 14, "21": 18, "22": 8, "23": 7, "24": 3, "25": 4, "26": 1, "27": 1, "29": 1, "31": 1}}`

## momentum

Signals skipped by reason: `{"gap": 157, "size": 334, "cash_or_limits": 9614, "correlation": 13, "circuit": 13, "no_bar": 14}`

Monte Carlo: `{"horizon_trades": 200, "final_return_pct": {"5": -31.88, "50": -19.3, "95": -3.42}, "max_drawdown_pct": {"5": 11.51, "50": 22.56, "95": 33.53}, "losing_streak": {"5": 9.0, "50": 13.0, "95": 21.0}, "p_drawdown_over": {"5": 1.0, "10": 0.9736, "20": 0.6378}, "p_loss": 0.9752, "streak_distribution": {"6": 3, "7": 39, "8": 160, "9": 341, "10": 529, "11": 599, "12": 646, "13": 611, "14": 501, "15": 388, "16": 320, "17": 216, "18": 175, "19": 131, "20": 86, "21": 76, "22": 56, "23": 39, "24": 25, "25": 13, "26": 14, "27": 9, "28": 6, "29": 6, "30": 2, "31": 4, "32": 2, "33": 2, "39": 1}}`
