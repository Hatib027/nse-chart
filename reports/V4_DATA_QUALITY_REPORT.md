# V4 Data Quality Report

Generated 2027-01-02T03:19:33+05:30 · config `cab77575903a` · data to 2027-01-01


| Check | Result |
|---|---|
| rows | 3273746 |
| duplicate_candles | 0 |
| invalid_ohlc | 0 |
| invalid_volume | 0 |
| sessions | 1738 |
| weekend_sessions | ["2020-02-01", "2020-11-14", "2023-11-12", "2024-01-20", "2024-03-02", "2024-05-18", "2025-02-01", "2026-02-01", "2026-11-08"] |
| first | "2020-01-01" |
| last | "2027-01-01" |
| missing_sessions_suspected | [["2021-11-03", "2021-11-08", 0.79], ["2022-08-05", "2022-08-10", 0.74]] |
| missing_candles_within_listing | 324158 |
| download_errors | ["2022-08-08 UnicodeDecodeError", "2026-12-26 ParserError", "2027-01-02 ParserError"] |
| bad_files | [] |
| action_coverage | 1.0 |
| action_unknown_share | 0.1 |
| data_hash | "d4cd99d0c467" |
| corporate_actions_applied | 500 |
| corporate_actions_rejected | [{"symbol": "360ONE", "date": "2023-03-02", "ratio": 2.0, "observed": 0.2763, "applied": false}, {"symbol": "AARTECH", "date": "2024-08-12", "ratio": 1.5, "observed": 0.3489, "applied": false}, {"symbol": "AHCL", "date": "2026-04-24", "ratio": 2.0, "observed": 0.1113, "applied": false}, {"symbol": "AHLEAST", "date": "2022-12-06", "ratio": 1.5, "observed": 0.3361, "applied": false}, {"symbol": "AKSHAR", "date": "2024-07-08", "ratio": 1.2, "observed": 0.6045, "applied": false}, {"symbol": "AVONMORE", "date": "2024-11-11", "ratio": 10.0, "observed": 0.13, "applied": false}, {"symbol": "BAJAJFINSV", "date": "2022-09-13", "ratio": 5.0, "observed": 0.1024, "applied": false}, {"symbol": "BAJFINANCE", "date": "2025-06-16", "ratio": 2.0, "observed": 0.1025, "applied": false}, {"symbol": "BCG", "date": "2021-10-12", "ratio": 1.25, "observed": 2.0588, "applied": false}, {"symbol": "BESTAGRO", "date": "2026-01-16", "ratio": 1.5, "observed": 0.073, "applied": false}, {"symbol": "BHARATRAS", "date": "2025-12-12", "ratio": 2.0, "observed": 0.2575, "applied": false}, {"symbol": "BOSCHLTD", "date": "2026-12-23", "ratio": 5.0, "observed": 0.0514, "applied": false}, {"symbol": "BURNPUR", "date": "2026-08-25", "ratio": 0.2, "observed": 1.8939, "applied": false}, {"symbol": "CGCL", "date": "2024-03-05", "ratio": 2.0, "observed": 0.2655, "applied": false}, {"symbol": "CUPID", "date": "2024-10-28", "ratio": 2.0, "observed": 0.0751, "applied": false}, {"symbol": "DANGEE", "date": "2022-09-06", "rati |
| unexplained_price_jumps | 1089 |
| unexplained_examples | [{"symbol": "VINNY", "date": "2023-05-23"}, {"symbol": "VINNY", "date": "2025-08-04"}, {"symbol": "VINYLINDIA", "date": "2022-12-26"}, {"symbol": "VIPCLOTHNG", "date": "2022-06-21"}, {"symbol": "VIPULLTD", "date": "2022-06-21"}, {"symbol": "VIPULLTD", "date": "2025-08-04"}, {"symbol": "VIPULLTD", "date": "2026-10-12"}, {"symbol": "VISASTEEL", "date": "2022-06-21"}, {"symbol": "VISASTEEL", "date": "2025-09-30"}, {"symbol": "VISHAL", "date": "2020-12-16"}, {"symbol": "VISHAL", "date": "2022-03-10"}, {"symbol": "VISHNU", "date": "2022-06-20"}, {"symbol": "VIVIDHA", "date": "2022-03-29"}, {"symbol": "VIVIDHA", "date": "2024-09-02"}, {"symbol": "VIVIMEDLAB", "date": "2025-12-26"}, {"symbol": "VLEGOV", "date": "2025-08-25"}, {"symbol": "VLEGOV", "date": "2026-09-07"}, {"symbol": "WALCHANNAG", "date": "2023-12-26"}, {"symbol": "WATERBASE", "date": "2026-08-17"}, {"symbol": "WEALTH", "date": "2022-06-21"}, {"symbol": "WEBELSOLAR", "date": "2022-06-21"}, {"symbol": "WEBELSOLAR", "date": "2024-10-08"}, {"symbol": "WEBELSOLAR", "date": "2025-03-25"}, {"symbol": "WEIZMANIND", "date": "2020-03-16"}, {"symbol": "WEWIN", "date": "2026-01-19"}, {"symbol": "WILLAMAGOR", "date": "2022-12-06"}, {"symbol": "WSI", "date": "2021-08-10"}, {"symbol": "WSI", "date": "2023-03-14"}, {"symbol": "XELPMOC", "date": "2020-11-10"}, {"symbol": "XPROINDIA", "date": "2021-07-20"}, {"symbol": "YAARI", "date": "2024-03-13"}, {"symbol": "ZEELEARN", "date": "2024-09-30"}, {"symbol": "ZENITHEXPO", "date": "2022-12- |
| historical_fundamentals | "Not used: no point-in-time source." |
| universe_membership | "Top 500 by trailing 60-session median turnover, decided each day." |
| sector_membership | "Today's sectors.csv applied to all years: sector results are survivorship-biased." |

Trading holidays are days NSE served no file. Circuit limits are not in the bhavcopy, so only one-price locked days are modelled. Renamed symbols appear as new listings.
