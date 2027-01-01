# V4 Robustness Report

Generated 2027-01-02T02:31:34+05:30 · config `cab77575903a` · data to 2027-01-01


Multiple testing: 23 rule sets counted. Data stops at the lock date.

## breakout

Share of neighbouring settings with positive expectancy: 0.0

### flat_round_trip_cost

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 0.3% | 1185 | -0.086 | 0.89 |
| 0.5% | 1185 | -0.134 | 0.82 |
| 0.8% | 1185 | -0.206 | 0.74 |
| 1.0% | 1185 | -0.255 | 0.69 |

### slippage_per_side

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 0.00% | 1185 | -0.296 | 0.65 |
| 0.15% | 1187 | -0.358 | 0.6 |
| 0.30% | 1188 | -0.425 | 0.55 |
| 0.50% | 1192 | -0.509 | 0.48 |

### atr_stop

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 1.0 | 1406 | -0.472 | 0.53 |
| 1.5 | 1187 | -0.358 | 0.6 |
| 2.0 | 1007 | -0.302 | 0.61 |
| 2.5 | 882 | -0.219 | 0.66 |
| 3.0 | 788 | -0.162 | 0.72 |

### reward_risk

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 1.5 | 1254 | -0.38 | 0.55 |
| 2.0 | 1187 | -0.358 | 0.6 |
| 3.0 | 1124 | -0.328 | 0.65 |
| 4.0 | 1099 | -0.301 | 0.69 |

### parameters

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| min_volx=1.2 | 1406 | -0.345 | 0.61 |
| min_volx=2.0 | 890 | -0.318 | 0.63 |
| min_adx=15.0 | 1545 | -0.345 | 0.61 |
| min_adx=25.0 | 802 | -0.348 | 0.61 |
| range_bars=15 | 1399 | -0.345 | 0.61 |
| range_bars=30 | 716 | -0.376 | 0.57 |

Bootstrap, development: `{"lo": -0.429, "hi": -0.183, "lo_adjusted": -0.498, "p_not_positive": 1.0, "trials": 23, "months": 40}`

### Market regime (filter off)

| Group | Trades | Expectancy R |
|---|---|---|
| BEARISH | 175 | -0.536 |
| BULLISH | 1163 | -0.345 |
| HIGH_VOLATILITY | 184 | -0.228 |
| SIDEWAYS | 217 | -0.111 |

### Sector

| Group | Trades | Expectancy R |
|---|---|---|
| Auto | 46 | -0.281 |
| Bank | 44 | -0.87 |
| Capital Goods | 40 | 0.011 |
| Consumer Durables | 56 | -0.274 |
| Energy | 260 | -0.373 |
| FMCG | 61 | -0.606 |
| Fin Services | 108 | -0.216 |
| Healthcare | 20 | -0.158 |
| IT | 30 | -0.756 |
| Media | 42 | -0.577 |
| Metal | 136 | -0.529 |
| PSU Bank | 146 | -0.176 |
| Pharma | 94 | -0.231 |
| Realty | 105 | -0.315 |

## pullback

Share of neighbouring settings with positive expectancy: 0.0

### flat_round_trip_cost

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 0.3% | 5302 | 0.004 | 1.02 |
| 0.5% | 5302 | -0.036 | 0.95 |
| 0.8% | 5302 | -0.096 | 0.86 |
| 1.0% | 5302 | -0.136 | 0.81 |

### slippage_per_side

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 0.00% | 5302 | -0.211 | 0.73 |
| 0.15% | 5340 | -0.267 | 0.67 |
| 0.30% | 5354 | -0.318 | 0.62 |
| 0.50% | 5389 | -0.385 | 0.56 |

### atr_stop

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 1.0 | 6701 | -0.354 | 0.61 |
| 1.5 | 5340 | -0.267 | 0.67 |
| 2.0 | 4565 | -0.23 | 0.66 |
| 2.5 | 4042 | -0.204 | 0.65 |
| 3.0 | 3657 | -0.187 | 0.63 |

### reward_risk

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 1.5 | 5493 | -0.277 | 0.63 |
| 2.0 | 5340 | -0.267 | 0.67 |
| 3.0 | 5277 | -0.24 | 0.71 |
| 4.0 | 5264 | -0.228 | 0.73 |

### parameters

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| touch_atr=0.0 | 4652 | -0.263 | 0.67 |
| touch_atr=0.5 | 5741 | -0.263 | 0.67 |
| min_volx=0.8 | 6162 | -0.266 | 0.67 |
| min_volx=1.3 | 4207 | -0.276 | 0.66 |
| pull_bars=3 | 5528 | -0.271 | 0.66 |
| pull_bars=8 | 4990 | -0.264 | 0.67 |

Bootstrap, development: `{"lo": -0.353, "hi": -0.103, "lo_adjusted": -0.417, "p_not_positive": 0.9998, "trials": 23, "months": 47}`

### Market regime (filter off)

| Group | Trades | Expectancy R |
|---|---|---|
| BEARISH | 789 | -0.328 |
| BULLISH | 4162 | -0.247 |
| HIGH_VOLATILITY | 640 | -0.157 |
| SIDEWAYS | 1020 | -0.324 |

### Sector

| Group | Trades | Expectancy R |
|---|---|---|
| Auto | 80 | -0.176 |
| Bank | 108 | -0.488 |
| Capital Goods | 52 | -0.082 |
| Consumer Durables | 79 | -0.394 |
| Energy | 301 | -0.124 |
| FMCG | 126 | -0.38 |
| Fin Services | 132 | -0.374 |
| Healthcare | 39 | -0.439 |
| IT | 51 | -0.198 |
| Media | 43 | -0.43 |
| Metal | 189 | -0.146 |
| Oil & Gas | 13 | 0.701 |
| Other | 3731 | -0.278 |
| PSU Bank | 166 | -0.231 |
| Pharma | 137 | -0.355 |
| Realty | 99 | -0.057 |

## momentum

Share of neighbouring settings with positive expectancy: 0.0

### flat_round_trip_cost

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 0.3% | 2241 | 0.049 | 1.09 |
| 0.5% | 2241 | 0.023 | 1.04 |
| 0.8% | 2241 | -0.016 | 0.98 |
| 1.0% | 2241 | -0.042 | 0.94 |

### slippage_per_side

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 0.00% | 2241 | -0.172 | 0.77 |
| 0.15% | 2247 | -0.21 | 0.73 |
| 0.30% | 2252 | -0.246 | 0.69 |
| 0.50% | 2266 | -0.291 | 0.64 |

### atr_stop

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 1.0 | 4046 | -0.375 | 0.64 |
| 1.5 | 2811 | -0.257 | 0.71 |
| 2.0 | 2247 | -0.21 | 0.73 |
| 2.5 | 1920 | -0.181 | 0.73 |
| 3.0 | 1743 | -0.195 | 0.67 |

### reward_risk

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| 1.5 | 2654 | -0.263 | 0.64 |
| 2.0 | 2438 | -0.242 | 0.68 |
| 3.0 | 2247 | -0.21 | 0.73 |
| 4.0 | 2135 | -0.194 | 0.75 |

### parameters

| Setting | Trades | Expectancy R | PF |
|---|---|---|---|
| min_rs_pct=0.8 | 3049 | -0.21 | 0.73 |
| min_rs_pct=0.95 | 1505 | -0.194 | 0.74 |
| min_adx=20.0 | 2434 | -0.195 | 0.75 |
| min_adx=30.0 | 1934 | -0.2 | 0.74 |
| hl_bars=5 | 2272 | -0.222 | 0.71 |
| hl_bars=20 | 2188 | -0.211 | 0.73 |

Bootstrap, development: `{"lo": -0.357, "hi": -0.021, "lo_adjusted": -0.452, "p_not_positive": 0.9865, "trials": 23, "months": 41}`

### Market regime (filter off)

| Group | Trades | Expectancy R |
|---|---|---|
| BEARISH | 352 | -0.378 |
| BULLISH | 2040 | -0.224 |
| HIGH_VOLATILITY | 281 | -0.272 |
| SIDEWAYS | 504 | -0.186 |

### Sector

| Group | Trades | Expectancy R |
|---|---|---|
| Auto | 19 | -0.061 |
| Bank | 27 | -0.467 |
| Capital Goods | 23 | -0.634 |
| Consumer Durables | 26 | -0.089 |
| Energy | 112 | -0.35 |
| FMCG | 11 | -0.803 |
| Fin Services | 29 | 0.444 |
| Healthcare | 9 | -0.879 |
| IT | 2 | 1.084 |
| Media | 23 | -0.868 |
| Metal | 73 | 0.057 |
| Oil & Gas | 10 | 0.494 |
| Other | 1722 | -0.215 |
| PSU Bank | 93 | -0.047 |
| Pharma | 32 | 0.121 |
| Realty | 39 | -0.438 |
