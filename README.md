# APEX: quantitative research on prediction markets and ETFs

A research project that asks a narrow question honestly: **can a simple, testable model beat
Kalshi's economic prediction markets, or a passive ETF portfolio, after costs?** So far the answer
is no, and the dashboard says so.

It includes a data pipeline, a research registry, a forward paper-trading engine and a
dashboard that runs on a laptop, a desktop or an iPhone. **There is no real-money trading
code**: every network call is a public, read-only GET, and nothing connects to a brokerage.

![tests](https://github.com/TH3SC13NT1ST/apex/actions/workflows/ci.yml/badge.svg)

## What's in it

| Area | What it does | Code |
|---|---|---|
| Data collection | Daily recording of every open Kalshi market in CPI, core CPI, payrolls, unemployment, fed funds and Fed-decision series, plus the Cleveland Fed CPI nowcast and ETF closes | `src/record_live.py`, `src/fetch_*.py` |
| Storage | SQLite cache rebuilt from unedited raw files; unique keys make every load idempotent | `src/store.py`, `src/ingest.py` |
| Settlement | Finds how recorded markets resolved; 2,600+ settled markets back to 2021 | `src/settle.py` |
| Research | Calibration, naive baselines, a nowcast model, two trading rules and an ETF trend backtest, each with month-clustered or block-bootstrap intervals | `src/calibration.py`, `src/baseline.py`, `src/nowcast_model.py`, `src/trade_check.py`, `src/backtest.py` |
| Registry | Re-computes every experiment from raw data, with verdict, trial number and holdout status | `src/research.py`, `src/metrics.py` |
| Paper trading | Forward-only hypothetical trades on fresh recorded quotes, sized and vetoed by an independent risk engine | `src/paper.py`, `src/risk.py` |
| Pipeline | record → ingest → settle → paper → research → health → export, with every failure recorded | `src/pipeline.py` |
| Dashboard | React + TypeScript app: command center, markets, paper trading, strategy registry, backtest lab, assistant, operations | `web/` |
| Local server | Serves the dashboard on 127.0.0.1 with fresh data and a safe manual refresh | `src/serve.py`, `src/ops.py` |
| Evolution Engine | Weekly research cycle: self-diagnostics, permanent mistake database, pre-registered champion-vs-challenger tests (dev gate, forward gate, human approval), research memory, ranked ideas, weekly report; hash-chained append-only ledger (see `docs/evolution.md`) | `src/evolution/`, `src/evolve.py` |

## Results so far

All numbers are recomputed by `src/research.py`; `docs/research_log.md` has the narrative.

| Experiment | Result | Verdict |
|---|---|---|
| Kalshi CPI calibration | Brier 0.071 at T-1h on 456 markets; priced-3% contracts happened 1% of the time | well calibrated |
| Last-month and 12-month-average CPI forecasters | Brier ~0.18-0.20 vs Kalshi ~0.07-0.08 | worse than the market |
| Trade the 12-month model's disagreements | about -6 to -8 cents per contract after fees | loses money |
| Fade longshots (buy NO at 5-20%) | wins ~90% of the time, ~0 cents per contract, CI -9 to +6 | no evidence of an edge |
| Cleveland Fed nowcast vs Kalshi (dev months) | Brier 0.110 vs 0.083 at T-1h | worse than the market |
| ETF 12-month trend (2007-2026) | CAGR 4.8%, Sharpe 0.49, max DD -10% vs SPY 10.7% / 0.61 / -51% | no evidence of an edge (a risk-control tool) |

The CPI holdout (events closing on or after 2025-09-01) is still locked, reserved for one clean test
of a future candidate. The trial count feeds a deflated Sharpe ratio so that trying many ideas raises the bar.

## Methodology guardrails

- **No look-ahead**: snapshots use only candles that ended before the snapshot; backtest weights at month t earn month t+1 (a test fails if that line is removed).
- **Costs included**: Kalshi trades pay the quoted ask (or 1 − bid) plus the taker fee; ETF trades pay 10 bp per dollar traded, and the lab adds slippage.
- **Honest intervals**: brackets of one CPI month share one outcome, so bootstraps resample whole months.
- **Overfitting**: every experiment is a counted trial; the lab tracks your own trials, offers an out-of-sample split and reports the deflated Sharpe ratio.
- **Separation**: backtests live under Research; paper trading is forward-only and can act only on quotes under 5 minutes old.
- **Failures shown**: failed ideas stay in the registry with the same prominence as successes.

## Running it

Requires Python 3.13 and Node 24. From the repo root:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python src\pipeline.py --record --etf    # collect today's data and build everything
scripts\serve_dashboard.cmd                            # build the site and open http://localhost:8765
```

`python src/pipeline.py --rebuild` recreates `data/apex.db` from raw files and `data/state/`.
Windows Task Scheduler runs `scripts\record_live.cmd` (the full pipeline) daily at 7:00 AM Central.
See `docs/deployment.md` for the cloud copy that keeps collecting when the laptop is off.

## The dashboard

| Page | What's on it |
|---|---|
| Command Center | Simulated portfolio value and return, today's and all-time P&L (realized and unrealized), cash, exposure, drawdown; a performance chart with 1D to ALL ranges, $ or %, strategy and SPY toggles, crosshair tooltips and full screen; allocation, open positions, the rule-based daily briefing, upcoming releases, strategy table and market pulse |
| Market Intelligence | Every open Kalshi market by category, searchable and sortable, with a watchlist (saved on the device), event pages (implied distribution, implied value over time, market vs model, contract table with spreads and volume) and contract price history |
| Economic Calendar | Releases with open markets: date, countdown, previous value, market-implied expectation and, for CPI only, the retired nowcast model |
| ETF Trend | Current signals, paper holdings, backtest growth and drawdowns |
| Paper Trading | Positions and history with filters, CSV export, allocation, risk limits, and a detail view per trade (timeline, reason, fees, estimated slippage, price since entry) |
| Strategies | The experiment registry (active, collecting evidence, untested, retired, benchmarks) and a page per strategy: hypothesis, rules, costs, backtest vs forward, intervals, deflated Sharpe, weaknesses, decision |
| Experiments | Every experiment, recomputed, with method, intervals and run history |
| Backtest Lab | ETF backtest with dates, capital, universe, lookback, costs, slippage, benchmark and out-of-sample split; monthly heatmap, return distribution, rolling Sharpe and volatility. Kalshi rule lab with P&L distribution. Robustness: parameter sensitivity, walk-forward, regimes, correlations. Forecast diagnostics: calibration, error distributions, market vs model |
| Research Assistant | Six questions answered by transparent rules from the data; declines anything else (no AI service is connected) |
| Operations | Last success, next run (with a missed-run warning), uptime, freshness per feed, schedule, collection and pipeline runs, errors, sources, storage and backup, notifications, manual refresh |

Every number is labelled by kind: **snapshot** (recorded daily, never "live"), **market** (what
prices imply), **model** (APEX or third-party forecasts, only CPI has one, and it is retired),
**backtest** (development data) or **forward paper** (simulated trades after the rules were frozen).
Charts plot only recorded data; with one day of forward history the chart shows one day.

Design: near-black and charcoal surfaces, teal for gains, red for losses, tabular numbers, a
colorblind-checked series palette, light and dark modes, a collapsible sidebar, Ctrl+K search, and a
phone layout with bottom navigation. It installs to an iPhone home screen (PWA) when served over
HTTPS, for example through Tailscale (see `docs/deployment.md`).

Architecture:

```
Task Scheduler 7:00 ─► pipeline.py ─► data/ (raw files, SQLite, state) ─► export_site.py ─► web/public/data/*.json
                                                                                              │
browser ◄── serve.py (127.0.0.1:8765: web/dist + live /data, /api/status, POST /api/refresh) ◄┘
```

`web/src/lib` holds the math (backtest, stats, analytics, positions, calendar, briefing), each with
vitest coverage; `web/src/components` the design system (ui, charts, palette); `web/src/pages` one file
per page. Screenshots are kept out of this public repository because they show the simulated
portfolio; they are saved locally in `docs/screenshots/` (git-ignored).

### Limitations

- Forward paper data started on 2026-12-17, so forward charts and metrics mean little for months.
- Only CPI has a model, and it is retired; payrolls, unemployment and Fed markets show prices only.
- Stocks and crypto are not collected; their page lists untested hypotheses only.
- Market data is a once-a-day snapshot. Nothing on the dashboard is live.
- Remote access needs one of the options in `docs/deployment.md`; none is set up.
- The laptop must be on and signed in at 7:00 AM, or the run waits until the next sign-in.
- Charts by [TradingView lightweight-charts](https://www.tradingview.com/lightweight-charts/).

## Tests

```powershell
.venv\Scripts\python -m pytest -q        # pipeline, paper trading, risk, research, metrics
cd web; npm test                         # browser backtester parity, analytics, positions, calendar, briefing
```

`scripts/make_parity_fixture.py` runs the Python backtester and rule tests on synthetic data and
saves the outputs; the TypeScript tests must reproduce them to 10+ decimal places.

## Layout

```
src/        pipeline, research and paper-trading code (Python)
tests/      pytest suite
web/        dashboard (Vite, React, TypeScript, lightweight-charts)
scripts/    scheduled-task wrapper, dashboard launcher, fixture generator
docs/       research log, decisions, dashboard plan, deployment
data/       raw and derived data (git-ignored; kept in a private data repo when deployed)
```

## Disclaimer

Research and education only. Not investment advice. Paper results are hypothetical and
ignore market impact beyond the displayed book size.
