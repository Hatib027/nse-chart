"""python -m v4.run [--offline] [--fetch-actions]  ->  public/data/v4/*.json and V4_*.md reports."""
import argparse, hashlib, json
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import nse_scanner as ns
from v4 import config as C, data as D, signals as S, engine as E, stats as T

NAMES = list(C.STRATEGIES)


def plain(x):
    """JSON-safe: dates to text, NaN to null (never to zero)."""
    if isinstance(x, dict): return {k: plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [plain(v) for v in x]
    if isinstance(x, pd.Timestamp): return f"{x:%Y-%m-%d}"
    if isinstance(x, (np.floating, float)): return None if not np.isfinite(x) else round(float(x), 4)
    if isinstance(x, np.integer): return int(x)
    if isinstance(x, np.bool_): return bool(x)
    return x


def between(trades, a=None, b=None):
    return [t for t in trades if (a is None or t["signal_date"] >= a) and (b is None or t["signal_date"] <= b)]


def walk_forward(prep, name, base):
    """Choose stop/target on the training window only, then trade the next window with that choice."""
    days = prep["cal"][prep["market"].regime != "UNKNOWN"]
    if len(days) == 0: return dict(folds=[], trades=[])
    end_all = min(days[-1], pd.Timestamp(C.LOCK_DATE))
    sigs = S.signals(prep, name, base)
    runs = {}
    for a in C.GRID["stop_atr"]:
        for r in C.GRID["reward_r"]:
            p = dict(base, stop_atr=a, reward_r=r)
            runs[(a, r)] = E.simulate(prep, sigs, p, end=end_all, portfolio=False)["trades"]
    folds, pooled = [], []
    start = days[0] + pd.DateOffset(months=C.WALK["train_months"])
    while start <= end_all:
        stop = start + pd.DateOffset(months=C.WALK["test_months"]) - pd.Timedelta(days=1)
        train_from = start - pd.DateOffset(months=C.WALK["train_months"])
        # training trades must have CLOSED before the test window opens
        train = {k: [t for t in v if t["signal_date"] >= train_from and t["exit_date"] < start] for k, v in runs.items()}
        usable = {k: np.mean([t["r"] for t in v]) for k, v in train.items() if len(v) >= 30}
        best = max(sorted(usable), key=usable.get) if usable else (base["stop_atr"], base["reward_r"])
        test = between(runs[best], start, stop)
        folds.append(dict(test_from=start, test_to=min(stop, end_all), stop_atr=best[0], reward_r=best[1],
                          chosen_on_training=bool(usable), train_expectancy_r=usable.get(best),
                          **T.trade_stats(test)))
        pooled += test
        start = stop + pd.Timedelta(days=1)
    return dict(folds=folds, summary=T.trade_stats(pooled))


def robustness(prep, name, p, lock):
    """Every run here stops at the lock date: nothing below ever sees forward OOS data."""
    base_sigs = S.signals(prep, name, p)
    run = lambda sigs=base_sigs, q=p, **kw: T.trade_stats(E.simulate(prep, sigs, q, end=lock, portfolio=False, **kw)["trades"])
    out = dict(
        flat_round_trip_cost={f"{c:.1%}": run(flat_cost=c) for c in (0.003, 0.005, 0.008, 0.010)},
        slippage_per_side={f"{s:.2%}": run(costs=dict(slippage=s)) for s in (0.0, 0.0015, 0.003, 0.005)},
        atr_stop={str(a): run(q=dict(p, stop_atr=a)) for a in (1.0, 1.5, 2.0, 2.5, 3.0)},
        reward_risk={str(r): run(q=dict(p, reward_r=r)) for r in (1.5, 2.0, 3.0, 4.0)},
        parameters={})
    for key, values in C.SENSITIVITY[name].items():
        for v in values:
            q = dict(p, **{key: v})
            out["parameters"][f"{key}={v}"] = run(S.signals(prep, name, q), q)
    k = C.COSTS
    stressed = run(costs=dict(slippage=k["slippage"] * 1.5, stt=k["stt"] * 1.5, exchange=k["exchange"] * 1.5,
                              stamp_buy=k["stamp_buy"] * 1.5, dp_per_sell=k["dp_per_sell"] * 1.5))
    out["costs_x1.5"] = stressed
    cells = [v for g in ("atr_stop", "reward_risk", "parameters") for v in out[g].values() if v["trades"]]
    out["share_of_neighbours_positive"] = T.num(np.mean([v["expectancy_r"] > 0 for v in cells]), 2) if cells else None
    return out


def evaluate(prep, name, trials):
    p = C.STRATEGIES[name]
    lock, dev_end = pd.Timestamp(C.LOCK_DATE), pd.Timestamp(C.DEV_END)
    after = lock + pd.Timedelta(days=1)
    sigs = S.signals(prep, name, p)
    edge = E.simulate(prep, sigs, p, portfolio=False)
    all_t = edge["trades"]
    history, oos = between(all_t, b=lock), between(all_t, a=after)
    periods = {"development": between(all_t, b=dev_end), "validation": between(all_t, dev_end + pd.Timedelta(days=1), lock),
               "forward_oos": oos}
    ports = {}
    for label, (a, b) in dict(development=(None, dev_end), validation=(dev_end + pd.Timedelta(days=1), lock),
                              history=(None, lock), forward_oos=(after, None)).items():
        days = prep["cal"][prep["market"].regime != "UNKNOWN"]
        days = days[(days >= (a or days[0])) & (days <= (b or days[-1]))]
        if len(days) == 0: ports[label] = None; continue
        run = E.simulate(prep, sigs, p, start=days[0], end=days[-1])
        ports[label] = run
    rob = robustness(prep, name, p, lock)
    status, why = T.classify(history, oos, T.bootstrap(oos, trials), rob["costs_x1.5"]["expectancy_r"])
    ungated = E.simulate(prep, S.signals(prep, name, p, gated=False), p, end=lock, portfolio=False)["trades"]
    group = lambda ts, key: {str(k): T.trade_stats([t for t in ts if key(t) == k]) for k in sorted({key(t) for t in ts})}
    hist_run = ports["history"]
    curve = hist_run["curve"] if hist_run else pd.DataFrame(columns=["equity", "invested"])
    port = {k: None if v is None else dict(**T.trade_stats(v["trades"]), **T.equity_stats(v["curve"]),
                                           skipped=v["skipped"]) for k, v in ports.items()}
    r = np.array([t["r"] for t in history])
    counts, edges = np.histogram(np.clip(r, -3, 4), bins=np.arange(-3, 4.5, 0.5))
    latest = prep["cal"][-1]
    candidates = []
    for c in sigs.get(latest, [])[:15]:
        f, close = c["factor"], c["close"] / c["factor"]
        stop = close - p["stop_atr"] * c["atr"] / f
        pf = C.PORTFOLIO
        qty = E.size(pf["capital"], pf["capital"], close, stop, c["turn"], 0, 0, pf)
        candidates.append(dict(symbol=c["symbol"], sector=c["sector"], close=close, stop=stop,
                               target=close + p["reward_r"] * (close - stop), qty=qty,
                               max_open=close + C.GAP["max_up_atr"] * c["atr"] / f))
    return dict(
        status=status, status_reason=why, parameters=p, candidates=candidates,
        edge={k: dict(**T.trade_stats(v), bootstrap=T.bootstrap(v, trials)) for k, v in periods.items()},
        portfolio=port,
        by_regime_ungated=group(ungated, lambda t: t["regime"]),
        by_sector=group(history, lambda t: t["sector"]),
        by_year=group(history, lambda t: t["signal_date"].year),
        walk_forward=walk_forward(prep, name, p), robustness=rob,
        monte_carlo=T.monte_carlo(history),
        returns=T.periodic_returns(curve),
        equity=[[d, v] for d, v in curve.equity.items()],
        rolling=T.rolling(history),
        distribution=[[float(e), int(c)] for e, c in zip(edges[:-1], counts)],
        journal=sorted(hist_run["trades"] if hist_run else [], key=lambda t: t["exit_date"])[-60:],
        journal_oos=ports["forward_oos"]["trades"] if ports.get("forward_oos") else [],
        open_positions=ports["forward_oos"]["open"] if ports.get("forward_oos") else [])


def market_view(prep):
    day = prep["cal"][-1]
    row = prep["market"].loc[day].to_dict()
    sectors = []
    for name, t in prep["sector_tables"].items():
        x = t.loc[day]
        if pd.isna(x.rs21): continue
        rank = prep["sector_rank"][name]
        sectors.append(dict(sector=name, rs_1w=x.rs5, rs_1m=x.rs21, rs_3m=x.rs63, momentum_pct=x.momentum,
                            rank=rank.loc[day], rank_change_1m=rank.loc[day] - rank.iloc[-22] if len(rank) > 22 else None))
    sectors.sort(key=lambda s: -(s["rank"] if np.isfinite(s["rank"]) else 0))
    eligible = [n for n, p in C.STRATEGIES.items() if row["regime"] in p["regimes"]]
    return dict(asof=day, **row, eligible_strategies=eligible, universe=int(prep["member"].loc[day].sum()), sectors=sectors)


def build(prep, quality):
    trials = C.PRIOR_TRIALS + len(NAMES)
    results = {n: evaluate(prep, n, trials) for n in NAMES}
    cover, unknown = quality.get("action_coverage"), quality.get("action_unknown_share")
    if cover is not None and (cover < 0.95 or unknown > 0.10):
        for r in results.values():
            r["status"] = "RESEARCH"
            r["status_reason"] = (f"Not classified: corporate actions looked up for {cover:.0%} of universe symbols, "
                                  f"{unknown:.0%} unknown to the source. Numbers below are provisional.")
    if C.rules_hash() != C.locked_hash():
        for r in results.values():
            r["status"] = "RESEARCH"
            r["status_reason"] = (f"Not classified: rules changed since the {C.LOCK_DATE} lock. "
                                  "Set a new LOCK_DATE and lock.json; earlier forward results no longer count.")
    ev = prep["events"]
    jumps = [dict(symbol=s, date=day) for s, d in prep["data"].items() for day in d.index[d.jump.values]]
    quality = dict(quality, corporate_actions_applied=sum(e["applied"] for e in ev),
                   corporate_actions_rejected=[e for e in ev if not e["applied"]],
                   unexplained_price_jumps=len(jumps), unexplained_examples=jumps[-40:],
                   historical_fundamentals="Not used: no point-in-time source.",
                   universe_membership=f"Top {C.UNIVERSE['size']} by trailing {C.UNIVERSE['turnover_window']}-session median turnover, decided each day.",
                   sector_membership="Today's sectors.csv applied to all years: sector results are survivorship-biased.")
    return dict(generated=datetime.now(ns.IST).isoformat(timespec="seconds"), config_hash=C.config_hash(),
                periods=dict(development_end=C.DEV_END, lock_date=C.LOCK_DATE), portfolio_config=C.PORTFOLIO,
                costs=C.COSTS, trials_counted=trials, market=market_view(prep), strategies=results, data_quality=quality)


# ---------------- reports: every number below is read from the result dictionary ----------------
def table(head, rows):
    f = lambda v: "—" if v is None else str(v)
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
                     + ["| " + " | ".join(f(v) for v in r) + " |" for r in rows])


def reports(res):
    s = res["strategies"]
    head = f"Generated {res['generated']} · config `{res['config_hash']}` · data to {res['market']['asof']}\n"
    cols = ["trades", "win_rate", "avg_win_r", "avg_loss_r", "expectancy_r", "profit_factor", "avg_hold"]
    pcols = ["trades", "expectancy_r", "total_return_pct", "cagr_pct", "max_drawdown_pct", "sharpe", "sortino", "recovery_factor"]
    rows = lambda period: table(["Strategy"] + cols, [[n] + [s[n]["edge"][period][c] for c in cols] for n in NAMES])
    prow = lambda period: table(["Strategy"] + pcols, [[n] + [(s[n]["portfolio"][period] or {}).get(c) for c in pcols] for n in NAMES])
    status = table(["Strategy", "Status", "Why"], [[n, s[n]["status"], s[n]["status_reason"]] for n in NAMES])
    out = {}
    out["V4_BACKTEST_REPORT.md"] = "\n\n".join(
        ["# V4 Backtest Report", head, status, "## Development, every signal (net of costs)", rows("development"),
         "## Validation, every signal", rows("validation"), "## ₹16,000 portfolio, development + validation", prow("history")]
        + [f"## {n}: annual returns %\n\n" + table(["Year", "Return"], list(s[n]["returns"]["annual"].items())) for n in NAMES]
        + [f"## {n}: monthly returns %\n\n" + table(["Month", "Return"], list(s[n]["returns"]["monthly"].items())) for n in NAMES])
    out["V4_OOS_VALIDATION.md"] = "\n\n".join(
        ["# V4 OOS Validation", head, f"Forward OOS starts after {res['periods']['lock_date']}. History before it had "
         "already been looked at by earlier versions, so it is not counted as OOS.", "## Forward OOS, every signal",
         rows("forward_oos"), "## Forward OOS, portfolio", prow("forward_oos"), "## Walk-forward (rolling, training window only)"]
        + [f"### {n}\n\n" + table(["From", "To", "Stop ATR", "Reward R", "Trades", "Expectancy R"],
                                  [[plain(f["test_from"]), plain(f["test_to"]), f["stop_atr"], f["reward_r"], f["trades"], f["expectancy_r"]]
                                   for f in s[n]["walk_forward"]["folds"]]) for n in NAMES])
    rob = ["# V4 Robustness Report", head, f"Multiple testing: {res['trials_counted']} rule sets counted. Data stops at the lock date."]
    for n in NAMES:
        r = s[n]["robustness"]
        rob.append(f"## {n}\n\nShare of neighbouring settings with positive expectancy: {r['share_of_neighbours_positive']}")
        for g in ("flat_round_trip_cost", "slippage_per_side", "atr_stop", "reward_risk", "parameters"):
            rob.append(f"### {g}\n\n" + table(["Setting", "Trades", "Expectancy R", "PF"],
                       [[k, v["trades"], v["expectancy_r"], v["profit_factor"]] for k, v in r[g].items()]))
        rob.append(f"Bootstrap, development: `{json.dumps(s[n]['edge']['development']['bootstrap'])}`")
        for g, title in (("by_regime_ungated", "Market regime (filter off)"), ("by_sector", "Sector")):
            rob.append(f"### {title}\n\n" + table(["Group", "Trades", "Expectancy R"],
                       [[k, v["trades"], v["expectancy_r"]] for k, v in s[n][g].items()]))
    out["V4_ROBUSTNESS_REPORT.md"] = "\n\n".join(rob)
    risk = ["# V4 Risk Analysis", head, "## Limits", table(["Setting", "Value"], list(res["portfolio_config"].items()))]
    for n in NAMES:
        h = s[n]["portfolio"]["history"] or {}
        risk.append(f"## {n}\n\nSignals skipped by reason: `{json.dumps(h.get('skipped'))}`\n\nMonte Carlo: "
                    f"`{json.dumps(s[n]['monte_carlo'])}`")
    out["V4_RISK_ANALYSIS.md"] = "\n\n".join(risk)
    q = res["data_quality"]
    out["V4_DATA_QUALITY_REPORT.md"] = "\n\n".join(
        ["# V4 Data Quality Report", head, table(["Check", "Result"], [[k, json.dumps(v)[:1500]] for k, v in q.items()]),
         "Trading holidays are days NSE served no file. Circuit limits are not in the bhavcopy, so only one-price "
         "locked days are modelled. Renamed symbols appear as new listings."])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="data/v4"); ap.add_argument("--out", default="public/data/v4")
    ap.add_argument("--reports", default="reports"); ap.add_argument("--offline", action="store_true")
    ap.add_argument("--fetch-actions", action="store_true")
    a = ap.parse_args()
    cache = Path(a.cache)
    end = datetime.now(ns.IST).date()
    hist, log = D.load_history(cache / "bhav", pd.Timestamp(C.DATA_START).date(), end, offline=a.offline)
    hist, quality = D.integrity(hist)
    quality.update(log)
    sectors = ns.load_sectors(Path("sectors.csv")).set_index("symbol").sector.to_dict()
    actions_file = cache / "actions.csv"
    if a.fetch_actions:
        u = C.UNIVERSE
        liquid = hist.groupby("symbol").turnover_cr.max()
        wanted = [S.INDEX] + sorted(liquid[liquid >= u["min_turnover_cr"]].index, key=lambda x: -liquid[x])
        D.fetch_actions(wanted, actions_file)
    ever = hist.groupby("symbol").turnover_cr.max()
    ever = [s for s in ever[ever >= C.UNIVERSE["min_turnover_cr"]].index if not S.ETF.search(s)]
    quality["action_coverage"], quality["action_unknown_share"] = (round(x, 3) for x in D.action_coverage(ever, actions_file))
    actions = D.load_actions(actions_file, D.MANUAL_ACTIONS)
    quality["data_hash"] = hashlib.sha256(pd.util.hash_pandas_object(
        hist[["symbol", "date", "open", "high", "low", "close", "qty"]], index=False).values.tobytes()
        + actions[["symbol", "ex_date", "ratio"]].to_csv(index=False).encode()).hexdigest()[:12]
    res = plain(build(S.prepare(hist, actions, sectors), quality))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    (out / "v4.json").write_text(json.dumps(res, allow_nan=False, separators=(",", ":")))
    rep = Path(a.reports); rep.mkdir(parents=True, exist_ok=True)
    for name, body in reports(res).items():
        (rep / name).write_text(body + "\n", encoding="utf-8")
    for n, v in res["strategies"].items():
        print(n, v["status"], "|", v["status_reason"])


if __name__ == "__main__":
    main()
