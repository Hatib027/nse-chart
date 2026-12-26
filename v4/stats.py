"""Metrics, bootstrap, Monte Carlo and the status rules. All random numbers use a fixed seed."""
import numpy as np
import pandas as pd

SEED, DRAWS = 20261226, 5000


def num(x, n=3):
    return None if x is None or not np.isfinite(x) else round(float(x), n)


def trade_stats(trades):
    if not trades:
        return dict(trades=0, win_rate=None, avg_win_r=None, avg_loss_r=None, expectancy_r=None, gross_r=None,
                    profit_factor=None, avg_hold=None, net_pnl=0.0)
    r = np.array([t["r"] for t in trades]); pnl = np.array([t["pnl"] for t in trades])
    loss = -pnl[pnl <= 0].sum()
    return dict(trades=len(r), win_rate=num(100 * (pnl > 0).mean(), 1),
                avg_win_r=num(r[r > 0].mean()) if (r > 0).any() else None,
                avg_loss_r=num(r[r <= 0].mean()) if (r <= 0).any() else None,
                expectancy_r=num(r.mean()), gross_r=num(np.mean([t["gross_r"] for t in trades])),
                profit_factor=num(pnl[pnl > 0].sum() / loss, 2) if loss > 0 else None,
                avg_hold=num(np.mean([t["held"] for t in trades]), 1), net_pnl=num(pnl.sum(), 2))


def equity_stats(curve: pd.DataFrame):
    if len(curve) < 2: return {}
    eq = curve.equity
    r = eq.pct_change().dropna()
    dd = eq / eq.cummax() - 1
    years = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
    down = np.sqrt((r.clip(upper=0) ** 2).mean())
    total = eq.iloc[-1] / eq.iloc[0] - 1
    money_dd = float((eq.cummax() - eq).max())
    return dict(total_return_pct=num(100 * total, 2),
                cagr_pct=num(100 * ((1 + total) ** (1 / years) - 1), 2) if years >= 0.5 else None,
                max_drawdown_pct=num(100 * dd.min(), 2),
                sharpe=num(r.mean() / r.std() * np.sqrt(252), 2) if r.std() > 0 else None,
                sortino=num(r.mean() / down * np.sqrt(252), 2) if down > 0 else None,
                recovery_factor=num((eq.iloc[-1] - eq.iloc[0]) / money_dd, 2) if money_dd > 0 else None,
                exposure_pct=num(100 * (curve.invested / eq).mean(), 1))


def periodic_returns(curve: pd.DataFrame):
    if curve.empty: return dict(monthly={}, annual={})
    def by(freq):
        last = curve.equity.groupby(curve.index.strftime(freq)).last()
        prev = last.shift().fillna(curve.equity.iloc[0])
        return {k: num(100 * v, 2) for k, v in (last / prev - 1).items()}
    return dict(monthly=by("%Y-%m"), annual=by("%Y"))


def bootstrap(trades, trials=1):
    """Block bootstrap by signal month (trades in one month are not independent).
    lo_adjusted applies a Bonferroni correction for the number of rule sets tried."""
    if len(trades) < 20: return None
    groups = {}
    for t in trades:
        groups.setdefault(f"{t['signal_date']:%Y-%m}", []).append(t["r"])
    blocks = [np.array(v) for v in groups.values()]
    if len(blocks) < 6: return None
    rng = np.random.default_rng(SEED)
    sums = np.array([b.sum() for b in blocks]); ns = np.array([len(b) for b in blocks])
    pick = rng.integers(0, len(blocks), (20000, len(blocks)))
    means = sums[pick].sum(1) / ns[pick].sum(1)
    alpha = 0.05 / max(trials, 1)
    return dict(lo=num(np.quantile(means, 0.025)), hi=num(np.quantile(means, 0.975)),
                lo_adjusted=num(np.quantile(means, alpha / 2)), p_not_positive=num((means <= 0).mean(), 4),
                trials=trials, months=len(blocks))


def monte_carlo(trades, risk_fraction=0.005, horizon=200):
    """Resample trade R values: what drawdowns and losing streaks could the same edge produce?"""
    if len(trades) < 20: return None
    r = np.array([t["r"] for t in trades])
    rng = np.random.default_rng(SEED)
    x = rng.choice(r, (DRAWS, horizon))
    eq = np.concatenate([np.ones((DRAWS, 1)), np.cumprod(1 + risk_fraction * x, axis=1)], axis=1)
    dd = (1 - eq / np.maximum.accumulate(eq, axis=1)).max(axis=1) * 100
    streak = np.zeros(DRAWS); run = np.zeros(DRAWS)
    for j in range(horizon):
        run = np.where(x[:, j] <= 0, run + 1, 0); streak = np.maximum(streak, run)
    q = lambda a: {str(p): num(np.percentile(a, p), 2) for p in (5, 50, 95)}
    counts, edges = np.histogram(streak, bins=np.arange(0, streak.max() + 2))
    return dict(horizon_trades=horizon, final_return_pct=q((eq[:, -1] - 1) * 100), max_drawdown_pct=q(dd),
                losing_streak=q(streak), p_drawdown_over={str(t): num((dd > t).mean(), 4) for t in (5, 10, 20)},
                p_loss=num((eq[:, -1] < 1).mean(), 4),
                streak_distribution={str(int(e)): int(c) for e, c in zip(edges[:-1], counts) if c})


def rolling(trades, n=30):
    t = sorted(trades, key=lambda x: x["exit_date"])
    out = []
    for i in range(n, len(t) + 1):
        w = t[i - n:i]
        s = trade_stats(w)
        out.append([f"{w[-1]['exit_date']:%Y-%m-%d}", s["win_rate"], s["profit_factor"]])
    return out


def concentration(trades, key):
    """Largest share of total net profit coming from one group (1.0 = everything)."""
    total = sum(t["r"] for t in trades)
    if total <= 0: return None
    groups = {}
    for t in trades:
        groups[key(t)] = groups.get(key(t), 0) + t["r"]
    return num(max(groups.values()) / total, 2)


def classify(history, oos, oos_boot, stressed_r):
    """history: all pre-lock trades (development + validation); oos: post-lock trades only."""
    h, o = trade_stats(history), trade_stats(oos)
    if h["trades"] == 0:
        return "RESEARCH", "Not yet tested: no trades."
    if h["trades"] >= 100 and h["expectancy_r"] <= 0:
        return "REJECTED", f"Net expectancy {h['expectancy_r']}R over {h['trades']} historical trades is not positive."
    if o["trades"] >= 100 and o["expectancy_r"] <= 0:
        return "REJECTED", f"Forward OOS expectancy {o['expectancy_r']}R is not positive."
    if h["trades"] < 100:
        return "INSUFFICIENT EVIDENCE", f"Only {h['trades']} historical trades (100 needed)."
    if stressed_r is None or stressed_r <= 0:
        return "INSUFFICIENT EVIDENCE", "Profit does not survive 1.5x costs."
    top_year = concentration(history, lambda t: t["signal_date"].year)
    top_sector = concentration(history, lambda t: t["sector"])
    if o["trades"] >= 100 and oos_boot and oos_boot["lo_adjusted"] > 0 and max(top_year or 1, top_sector or 1) <= 0.5:
        return "VALIDATED", "Forward OOS evidence, adjusted lower bound above zero, survives higher costs."
    return "PROMISING", f"Positive on history; {o['trades']} of 100 forward OOS trades collected."
