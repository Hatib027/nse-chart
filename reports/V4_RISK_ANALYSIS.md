# V4 Risk Analysis

Generated 2026-12-30T03:20:05+05:30 · config `cab77575903a` · data to 2026-12-29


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

Monte Carlo: `{"horizon_trades": 200, "final_return_pct": {"5": -34.92, "50": -23.9, "95": -10.54}, "max_drawdown_pct": {"5": 14.9, "50": 25.68, "95": 36.0}, "losing_streak": {"5": 7.0, "50": 10.0, "95": 16.0}, "p_drawdown_over": {"5": 1.0, "10": 0.9946, "20": 0.8072}, "p_loss": 0.9992, "streak_distribution": {"5": 7, "6": 122, "7": 390, "8": 619, "9": 837, "10": 765, "11": 632, "12": 541, "13": 356, "14": 265, "15": 147, "16": 97, "17": 79, "18": 59, "19": 30, "20": 21, "21": 13, "22": 8, "23": 2, "24": 2, "25": 4, "26": 3, "27": 1}}`

## momentum

Signals skipped by reason: `{"gap": 157, "size": 334, "cash_or_limits": 9614, "correlation": 13, "circuit": 13, "no_bar": 14}`

Monte Carlo: `{"horizon_trades": 200, "final_return_pct": {"5": -31.72, "50": -19.4, "95": -3.15}, "max_drawdown_pct": {"5": 11.77, "50": 22.72, "95": 33.32}, "losing_streak": {"5": 9.0, "50": 13.0, "95": 21.0}, "p_drawdown_over": {"5": 1.0, "10": 0.9734, "20": 0.645}, "p_loss": 0.9742, "streak_distribution": {"6": 5, "7": 31, "8": 153, "9": 344, "10": 533, "11": 630, "12": 651, "13": 604, "14": 487, "15": 402, "16": 325, "17": 218, "18": 142, "19": 122, "20": 94, "21": 67, "22": 43, "23": 41, "24": 32, "25": 25, "26": 16, "27": 7, "28": 4, "29": 5, "30": 5, "31": 4, "32": 3, "33": 2, "35": 1, "36": 1, "37": 1, "38": 1, "44": 1}}`
