# V4 Risk Analysis

Generated 2027-01-02T03:19:33+05:30 · config `cab77575903a` · data to 2027-01-01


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

Monte Carlo: `{"horizon_trades": 200, "final_return_pct": {"5": -40.56, "50": -30.51, "95": -18.33}, "max_drawdown_pct": {"5": 21.05, "50": 31.83, "95": 41.31}, "losing_streak": {"5": 8.0, "50": 11.0, "95": 19.0}, "p_drawdown_over": {"5": 1.0, "10": 0.9998, "20": 0.9658}, "p_loss": 1.0, "streak_distribution": {"6": 15, "7": 126, "8": 357, "9": 558, "10": 740, "11": 711, "12": 599, "13": 503, "14": 383, "15": 289, "16": 206, "17": 152, "18": 109, "19": 88, "20": 53, "21": 30, "22": 29, "23": 13, "24": 17, "25": 7, "26": 6, "27": 4, "29": 3, "33": 1, "35": 1}}`

## pullback

Signals skipped by reason: `{"gap": 92, "size": 1587, "cash_or_limits": 7787, "correlation": 11, "circuit": 7, "no_bar": 2}`

Monte Carlo: `{"horizon_trades": 200, "final_return_pct": {"5": -34.93, "50": -23.93, "95": -10.95}, "max_drawdown_pct": {"5": 15.03, "50": 25.77, "95": 35.94}, "losing_streak": {"5": 7.0, "50": 10.0, "95": 16.0}, "p_drawdown_over": {"5": 1.0, "10": 0.9944, "20": 0.8148}, "p_loss": 0.9992, "streak_distribution": {"5": 11, "6": 108, "7": 370, "8": 642, "9": 880, "10": 851, "11": 623, "12": 476, "13": 344, "14": 228, "15": 146, "16": 97, "17": 87, "18": 52, "19": 32, "20": 15, "21": 13, "22": 4, "23": 9, "24": 7, "25": 1, "26": 3, "28": 1}}`

## momentum

Signals skipped by reason: `{"gap": 157, "size": 334, "cash_or_limits": 9614, "correlation": 13, "circuit": 13, "no_bar": 14}`

Monte Carlo: `{"horizon_trades": 200, "final_return_pct": {"5": -31.85, "50": -19.23, "95": -3.56}, "max_drawdown_pct": {"5": 11.58, "50": 22.35, "95": 33.32}, "losing_streak": {"5": 9.0, "50": 13.0, "95": 20.0}, "p_drawdown_over": {"5": 1.0, "10": 0.9764, "20": 0.6326}, "p_loss": 0.9728, "streak_distribution": {"5": 1, "6": 4, "7": 32, "8": 155, "9": 313, "10": 501, "11": 671, "12": 635, "13": 636, "14": 519, "15": 411, "16": 311, "17": 216, "18": 136, "19": 129, "20": 84, "21": 60, "22": 54, "23": 41, "24": 26, "25": 24, "26": 12, "27": 6, "28": 5, "29": 5, "30": 4, "31": 2, "32": 1, "33": 1, "34": 2, "35": 1, "36": 1, "37": 1}}`
