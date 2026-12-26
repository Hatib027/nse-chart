"""Every V4 number lives here. Changing any of it changes config_hash(), which voids the forward OOS record."""
import hashlib, json
from pathlib import Path

# Periods are fixed calendar dates, so no day can drift from out-of-sample into development.
DATA_START = "2020-01-01"
DEV_END = "2024-12-31"
LOCK_DATE = "2026-12-26"          # rules frozen on this day; only later signals count as OOS

UNIVERSE = dict(size=500, min_price=20.0, min_turnover_cr=5.0, turnover_window=60, warmup=252)

PORTFOLIO = dict(capital=16000.0, risk_pct=0.005, max_risk_rs=80.0, max_position_pct=0.20,
                 max_sector_pct=0.30, max_positions=5, max_open_risk_pct=0.025,
                 max_correlation=0.70, corr_window=60, max_adtv_pct=0.01)

# Zerodha equity delivery, as published Dec 2026. Applied to all years (a stated simplification).
COSTS = dict(stt=0.001, exchange=0.0000307, sebi=0.000001, stamp_buy=0.00015, gst=0.18,
             brokerage=0.0, dp_per_sell=15.34, slippage=0.0015)

GAP = dict(max_up_atr=1.0, unexplained_low=0.70, unexplained_high=1.45, block_sessions=252)

STRATEGIES = {
    "breakout": dict(
        regimes=["BULLISH"], range_bars=20, max_range_atr=6.0, min_volx=1.5, min_adx=20.0,
        sector_top_frac=0.5, stop_atr=1.5, reward_r=2.0, max_hold=20, exit_ema=20, trail_atr=None),
    "pullback": dict(
        regimes=["BULLISH", "SIDEWAYS"], touch_atr=0.25, pull_bars=5, min_rsi=40.0, max_rsi=68.0, min_volx=1.0,
        min_rs=0.0, stop_atr=1.5, reward_r=2.0, max_hold=15, exit_ema=50, trail_atr=None),
    "momentum": dict(
        regimes=["BULLISH"], min_rs_pct=0.90, min_adx=25.0, min_volx=1.2, hl_bars=10,
        stop_atr=2.0, reward_r=3.0, max_hold=40, exit_ema=None, trail_atr=2.5),
}

# The only values walk-forward may choose between (on the training window alone).
GRID = dict(stop_atr=[1.5, 2.0, 2.5], reward_r=[2.0, 3.0])
WALK = dict(train_months=24, test_months=6)

# One-at-a-time neighbours for the sensitivity report.
SENSITIVITY = {
    "breakout": dict(min_volx=[1.2, 2.0], min_adx=[15.0, 25.0], range_bars=[15, 30]),
    "pullback": dict(touch_atr=[0.0, 0.5], min_volx=[0.8, 1.3], pull_bars=[3, 8]),
    "momentum": dict(min_rs_pct=[0.80, 0.95], min_adx=[20.0, 30.0], hl_bars=[5, 20]),
}
# Older experiments already run in this repository, counted in the multiple-testing correction.
PRIOR_TRIALS = 20


def rules_hash() -> str:
    """Settings plus the strategy and execution code. v4/lock.json records the value frozen on LOCK_DATE."""
    here = Path(__file__).parent
    code = b"".join((here / f).read_bytes().replace(b"\r\n", b"\n") for f in ("signals.py", "engine.py", "data.py"))
    return hashlib.sha256(config_hash().encode() + code).hexdigest()[:12]


def locked_hash():
    f = Path(__file__).with_name("lock.json")
    return json.loads(f.read_text())["rules_hash"] if f.exists() else None


def config_hash() -> str:
    body = json.dumps([DATA_START, DEV_END, LOCK_DATE, UNIVERSE, PORTFOLIO, COSTS, GAP, STRATEGIES, GRID, WALK], sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()[:12]
