/* V4 research section. Self-contained: reads /data/v4/v4.json and draws inside #v4root. No third-party code. */
(() => {
const root = document.getElementById('v4root'); if (!root) return;
const esc = v => String(v ?? '—').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const n = (v, d = 2) => v === null || v === undefined || !Number.isFinite(Number(v)) ? '—' : Number(v).toFixed(d);
const pc = (v, d = 1) => n(v, d) === '—' ? '—' : n(v, d) + '%';
const frac = v => v === null || v === undefined ? '—' : pc(v * 100);
const table = (head, rows) => rows.length ? `<div class="tablewrap"><table><thead><tr>${head.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c && c.html !== undefined ? c.html : esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>` : '<div class="empty">No data yet.</div>';
const card = (title, body) => `<article class="card" style="margin-bottom:12px"><h2>${esc(title)}</h2>${body}</article>`;
const color = v => v > 0 ? 'var(--green)' : v < 0 ? 'var(--red)' : 'var(--muted)';
const NAMES = {breakout: 'Breakout', pullback: 'Pullback', momentum: 'Momentum'};
const TABS = ['Market', 'Scanners', 'Compare', 'Development', 'OOS', 'Walk-forward', 'Monte Carlo', 'Portfolio', 'Risk', 'Journal', 'Data quality'];
let D = null, tab = 'Market', who = 'breakout';

function line(points, label, fmt = v => n(v)) {
  const p = points.filter(x => x[1] !== null); if (p.length < 2) return `<div class="empty">${esc(label)}: not enough data.</div>`;
  const W = 900, H = 180, ys = p.map(x => x[1]), lo = Math.min(...ys), hi = Math.max(...ys), span = hi - lo || 1;
  const xy = (v, i) => [i / (p.length - 1) * W, H - 8 - (v - lo) / span * (H - 16)];
  const path = p.map((x, i) => (i ? 'L' : 'M') + xy(x[1], i).map(a => a.toFixed(1)).join(' ')).join('');
  return `<div class="sub">${esc(label)} · ${esc(p[0][0])} → ${esc(p.at(-1)[0])} · low ${fmt(lo)} · high ${fmt(hi)} · last ${fmt(ys.at(-1))} <span data-read></span></div>
  <svg class="v4line" data-p='${esc(JSON.stringify(p))}' viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" style="width:100%;height:180px"><path d="${path}" fill="none" stroke="var(--accent)" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg>`;
}
function bars(items, label) {                       // [name, value, note]
  if (!items.length) return '<div class="empty">No data yet.</div>';
  const max = Math.max(...items.map(i => Math.abs(i[1] ?? 0)), 1e-9);
  return `<div class="sub">${esc(label)}</div>` + items.map(([k, v, note]) => `<div style="display:grid;grid-template-columns:130px 1fr 150px;gap:8px;align-items:center;margin:3px 0"><span>${esc(k)}</span><div class="bar"><i style="width:${Math.abs(v ?? 0) / max * 100}%;background:${color(v)}"></i></div><span style="text-align:right">${n(v, 3)} ${esc(note ?? '')}</span></div>`).join('');
}
function heatmap(monthly) {
  const years = [...new Set(Object.keys(monthly).map(k => k.slice(0, 4)))].sort();
  return table(['Year', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], years.map(y => [y, ...Array.from({length: 12}, (_, m) => {
    const v = monthly[`${y}-${String(m + 1).padStart(2, '0')}`];
    if (v === undefined || v === null) return '—';
    const a = Math.min(Math.abs(v) / 3, 1) * 45;
    return {html: `<span style="display:block;padding:2px 4px;border-radius:4px;background:color-mix(in srgb, ${color(v)} ${a}%, transparent)">${n(v, 1)}</span>`};
  })]));
}
const S = () => D.strategies[who];
const EDGE = ['Trades', 'Win %', 'Avg win R', 'Avg loss R', 'Net expectancy R', 'Profit factor', 'Avg hold'];
const edge = x => x ? [x.trades, n(x.win_rate, 1), n(x.avg_win_r), n(x.avg_loss_r), n(x.expectancy_r, 3), n(x.profit_factor), n(x.avg_hold, 1)] : Array(7).fill('—');
const PORT = ['Trades', 'Expectancy R', 'Return', 'CAGR', 'Max DD', 'Sharpe', 'Sortino', 'Recovery', 'Exposure'];
const port = x => x ? [x.trades, n(x.expectancy_r, 3), pc(x.total_return_pct, 2), pc(x.cagr_pct, 2), pc(x.max_drawdown_pct, 2), n(x.sharpe), n(x.sortino), n(x.recovery_factor), pc(x.exposure_pct)] : Array(9).fill('—');
const periodView = period => card(`${period.replace('_', ' ')} · every signal, net of costs`, table(['Strategy', ...EDGE, '95% range of expectancy'], Object.entries(D.strategies).map(([k, v]) => { const e = v.edge[period], b = e.bootstrap; return [NAMES[k], ...edge(e), b ? `${n(b.lo, 3)} to ${n(b.hi, 3)}` : '—']; })))
  + card('₹16,000 portfolio', table(['Strategy', ...PORT], Object.entries(D.strategies).map(([k, v]) => [NAMES[k], ...port(v.portfolio[period])])));
const trades = rows => table(['Stock', 'Signal', 'Entry date', 'Exit date', 'Qty', 'Signal-open price', 'Fill', 'Exit', 'Net ₹', 'R', 'Why'],
  [...rows].reverse().map(t => [t.symbol, t.signal_date, t.entry_date, t.exit_date, t.qty, n(t.entry), n(t.fill), n(t.exit), n(t.pnl), n(t.r), t.why]));

const VIEWS = {
  Market() {
    const m = D.market;
    const cells = [['Regime', m.regime], ['Volatility', `${m.vol_class || '—'} (${n(m.vol_ratio)}× median)`], ['Above EMA 20 / 50 / 200', `${n(m.breadth20, 0)} / ${n(m.breadth50, 0)} / ${n(m.breadth200, 0)}%`], ['Advance / decline', `${m.advancers} / ${m.decliners}`], ['Eligible today', m.eligible_strategies.map(x => NAMES[x]).join(', ') || 'None']];
    return `<div class="grid regimegrid">${cells.map(([k, v]) => `<div class="card"><h2>${k}</h2><div class="metric" style="font-size:15px">${esc(v)}</div></div>`).join('')}</div>`
      + card('Sector rotation (relative to NIFTYBEES)', table(['Sector', '1W RS', '1M RS', '3M RS', 'Momentum', 'Rank', 'Rank change 1M'], m.sectors.map(s => [s.sector, frac(s.rs_1w), frac(s.rs_1m), frac(s.rs_3m), pc(s.momentum_pct, 0), frac(s.rank), frac(s.rank_change_1m)])));
  },
  Scanners() {
    return Object.entries(D.strategies).map(([k, v]) => card(`${NAMES[k]} scanner · ${v.status}`,
      `<p class="sub">Candidates from the ${esc(D.market.asof)} close. Buy at the next open only if it is not above “Max open”. A scan result is not a validated signal.</p>`
      + table(['Stock', 'Sector', 'Close', 'Max open', 'Stop', 'Target', 'Qty'], v.candidates.map(c => [c.symbol, c.sector, n(c.close), n(c.max_open), n(c.stop), n(c.target), c.qty])))).join('');
  },
  Compare() {
    return card('Strategy comparison, all history before the lock', bars(Object.entries(D.strategies).map(([k, v]) => [NAMES[k], v.walk_forward.summary ? v.walk_forward.summary.expectancy_r : null, `${v.walk_forward.summary?.trades ?? 0} trades`]), 'Walk-forward net expectancy (R)'))
      + card('Status', table(['Strategy', 'Status', 'Why'], Object.entries(D.strategies).map(([k, v]) => [NAMES[k], v.status, v.status_reason])));
  },
  Development: () => periodView('development') + periodView('validation'),
  OOS: () => `<div class="notice">Only signals after ${esc(D.periods.lock_date)} count here. Earlier data had already been examined, so it is not called out-of-sample.</div>` + periodView('forward_oos'),
  'Walk-forward': () => card(`${NAMES[who]} · stop and target chosen on the previous 24 months only`, table(['Test from', 'Test to', 'Stop ATR', 'Reward R', 'Train exp. R', 'Trades', 'Test exp. R', 'PF'], S().walk_forward.folds.map(f => [f.test_from, f.test_to, f.stop_atr, f.reward_r, n(f.train_expectancy_r, 3), f.trades, n(f.expectancy_r, 3), n(f.profit_factor)]))),
  'Monte Carlo'() {
    const m = S().monte_carlo; if (!m) return '<div class="empty">Needs at least 20 historical trades.</div>';
    const q = o => [n(o['5']), n(o['50']), n(o['95'])];
    return card(`${NAMES[who]} · ${m.horizon_trades} resampled trades at 0.5% risk`, table(['Measure', '5th pct', 'Median', '95th pct'], [['Return %', ...q(m.final_return_pct)], ['Max drawdown %', ...q(m.max_drawdown_pct)], ['Longest losing streak', ...q(m.losing_streak)]]))
      + card('Drawdown probability', table(['Drawdown above', 'Probability'], Object.entries(m.p_drawdown_over).map(([k, v]) => [k + '%', frac(v)])))
      + card('Longest losing streak distribution', bars(Object.entries(m.streak_distribution).map(([k, v]) => [k + ' losses', v / 50, '%']), '% of simulations'));
  },
  Portfolio() {
    const s = S(), e = s.equity; let peak = -Infinity;
    const dd = e.map(([d, v]) => { peak = Math.max(peak, v); return [d, (v / peak - 1) * 100]; });
    return card(`${NAMES[who]} · ₹16,000 account, marked to market daily, before the lock date`, line(e, 'Equity ₹', v => n(v, 0)) + line(dd, 'Drawdown %'))
      + card('Monthly returns %', heatmap(s.returns.monthly)) + card('Annual returns', table(['Year', 'Return'], Object.entries(s.returns.annual).map(([k, v]) => [k, pc(v, 2)])))
      + card('Trade outcome distribution (R)', table(['R range', 'Trades'], s.distribution.filter(x => x[1]).map(([k, v]) => [`${k} to ${k + 0.5}`, v])) + '<p class="sub">Outcomes beyond -3R or +4R are counted in the end ranges.</p>')
      + card('Rolling 30 trades', line(s.rolling.map(r => [r[0], r[1]]), 'Win rate %') + line(s.rolling.map(r => [r[0], r[2]]), 'Profit factor'))
      + card('Sector performance', bars(Object.entries(s.by_sector).map(([k, v]) => [k, v.expectancy_r, `${v.trades} trades`]), 'Net expectancy R (today’s sector list: survivorship-biased)'));
  },
  Risk() {
    const s = S(), r = s.robustness, P = D.portfolio_config;
    const grid = (title, o) => card(title, table(['Setting', 'Trades', 'Expectancy R', 'PF'], Object.entries(o).map(([k, v]) => [k, v.trades, n(v.expectancy_r, 3), n(v.profit_factor)])));
    return card('Portfolio limits', table(['Limit', 'Value'], Object.entries(P)))
      + card('Signals not taken (portfolio run)', table(['Reason', 'Count'], Object.entries(s.portfolio.history?.skipped ?? {})))
      + `<div class="notice">Share of neighbouring settings with positive expectancy: ${n(r.share_of_neighbours_positive)} · rule sets counted for multiple testing: ${D.trials_counted}</div>`
      + grid('Flat round-trip cost', r.flat_round_trip_cost) + grid('Slippage per side', r.slippage_per_side) + grid('ATR stop', r.atr_stop) + grid('Reward to risk', r.reward_risk) + grid('Parameter sensitivity', r.parameters)
      + grid('All costs × 1.5', {'×1.5': r['costs_x1.5']}) + grid('By market regime (filter off)', s.by_regime_ungated) + grid('By year', s.by_year);
  },
  Journal: () => card(`${NAMES[who]} · forward trades`, trades(S().journal_oos)) + card('Open forward positions', table(['Stock', 'Entry date', 'Qty', 'Unrealised R'], S().open_positions.map(p => [p.symbol, p.entry_date, p.qty, n(p.unrealised_r)]))) + card('Last 60 historical simulated trades', trades(S().journal)),
  'Data quality': () => card('Checks from this run', table(['Check', 'Result'], Object.entries(D.data_quality).map(([k, v]) => { const t = typeof v === 'object' ? JSON.stringify(v) : String(v); return [k.replaceAll('_', ' '), {html: `<div style="white-space:normal;max-width:900px;text-align:left">${esc(t.length > 900 ? t.slice(0, 900) + ' …' : t)}</div>`}]; }))),
};

function report() {
  const rows = Object.entries(D.strategies).flatMap(([k, v]) => [['development', 'Development'], ['validation', 'Validation'], ['forward_oos', 'Forward OOS']].map(([p, label]) => {
    const e = v.edge[p] || {}, a = v.portfolio[p] || {};
    return [NAMES[k], label, e.trades ?? 0, pc(e.win_rate), n(e.expectancy_r, 3), n(e.profit_factor), a.trades ?? 0, pc(a.total_return_pct, 2), pc(a.max_drawdown_pct, 2), v.status];
  }));
  return card('V4 backtesting report', `<p class="sub">Net of charges and slippage. “Signal” columns take every signal at up to ₹80 risk; “₹16k” columns are what the account could actually have traded. Forward OOS counts only signals after ${esc(D.periods.lock_date)}.</p>`
    + table(['Strategy', 'Sample', 'Signal trades', 'Win rate', 'Expectancy R', 'Profit factor', '₹16k trades', '₹16k return', '₹16k max DD', 'Status'], rows));
}
function draw() {
  const head = '<div class="sectionhead"><h2>V4 · research engine</h2><span>Three separate strategies · split-adjusted · ₹16,000 portfolio</span></div>';
  if (!D) { root.innerHTML = head + '<div class="notice">V4 backtesting report: no results yet. V4 has not been run on real NSE data yet. Run the “v4-research” workflow in GitHub Actions. Nothing is shown until real results exist.</div>'; return; }
  const pick = !['Market', 'Scanners', 'Compare', 'Development', 'OOS', 'Data quality'].includes(tab);
  root.innerHTML = head
    + `<div class="notice">As-of ${esc(D.market.asof)} · config ${esc(D.config_hash)} · data ${esc(D.data_quality.data_hash)} · ${Object.entries(D.strategies).map(([k, v]) => `<b>${NAMES[k]}: ${esc(v.status)}</b>`).join(' · ')}</div>`
    + report()
    + `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px">${TABS.map(t => `<button class="button" data-tab="${t}" style="${t === tab ? 'border-color:var(--accent);color:var(--accent)' : ''}">${t}</button>`).join('')}${pick ? `<select class="button" data-who aria-label="Strategy">${Object.entries(NAMES).map(([k, v]) => `<option value="${k}" ${k === who ? 'selected' : ''}>${v}</option>`).join('')}</select>` : ''}</div>`
    + VIEWS[tab]();
}
root.addEventListener('click', e => { const t = e.target.closest('[data-tab]'); if (t) { tab = t.dataset.tab; draw(); } });
root.addEventListener('change', e => { if (e.target.matches('[data-who]')) { who = e.target.value; draw(); } });
root.addEventListener('mousemove', e => {
  const svg = e.target.closest('svg.v4line'); if (!svg) return;
  const p = JSON.parse(svg.dataset.p), box = svg.getBoundingClientRect(), i = Math.round((e.clientX - box.left) / box.width * (p.length - 1)), x = p[Math.max(0, Math.min(p.length - 1, i))];
  svg.previousElementSibling.querySelector('[data-read]').textContent = `· ${x[0]}: ${n(x[1])}`;
});
function load() { fetch('/data/v4/v4.json?ts=' + Date.now()).then(r => r.ok ? r.json() : null).catch(() => null).then(d => { D = d; draw(); }); }
document.getElementById('refresh')?.addEventListener('click', load);
load();
})();
