# APEX research dashboard: audit and implementation plan (2026-12-18)

## 1. Audit of what exists

| Piece | Where | State |
|---|---|---|
| Settled Kalshi CPI archive (508 markets, 63 months) | `src/fetch_kalshi.py`, `data/raw/kalshi/` | done |
| Hourly candles and T-24h / T-1h snapshots | `src/fetch_candles.py`, `src/snapshots.py`, `data/processed/cpi_snapshots.csv` | done |
| Calibration table and chart | `src/calibration.py`, `src/plot_calibration.py` | done |
| Naive CPI baselines and Brier scores, month-clustered bootstrap | `src/baseline.py` | done |
| Paper P&L of two Kalshi rules after taker fees | `src/trade_check.py` | done, no edge |
| Monthly ETF backtester (trend 12m vs equal weight, 60/40, SPY) | `src/fetch_etfs.py`, `src/backtest.py` | done, G2 passed |
| Cleveland Fed nowcast model vs Kalshi (dev months only, holdout locked) | `src/fetch_nowcast.py`, `src/nowcast_model.py` | done, G3 no-go |
| Risk checker (2% position, 10% event, 3%/6% stops, no averaging down) | `src/risk.py` | skeleton, no broker |
| Daily live recorder: KXCPI, KXCPICORE, KXPAYROLLS, KXU3, KXFED, KXFEDDECISION + nowcast | `src/record_live.py`, Task Scheduler 7:00 AM CT | running since 2026-12-18 |
| Tests | `tests/` | 23 pass |

Gaps the dashboard needs filled:
- Live data is raw JSON files per run. No database, no duplicate protection, no record of failed or missed runs.
- Nothing fetches settlement results for recorded markets, so forward forecasts can't be scored yet.
- No forward paper-trading engine: `trade_check.py` is historical only.
- Only one machine collects data; if the laptop is off for days, data is lost.
- The repo is public on GitHub and `data/` is git-ignored (good). Nothing is deployed.

## 2. Principles

- Reuse the existing modules; the dashboard reads their outputs, it does not re-implement the research.
- Historical backtests and forward paper trading are stored and shown separately, always labelled.
- Every strategy we tried is listed, including the failures, with its confidence interval and trial count.
- No real-money trading code. The only network calls are public read-only GETs.
- No made-up numbers: an empty section says why it is empty.

## 3. Architecture

```
Kalshi public API ─┐
Cleveland Fed     ─┼─> record_live.py (existing) ─> raw JSON (kept, never edited)
Yahoo (yfinance)  ─┘                                   │
                                                     ingest.py ─> SQLite data/apex.db
                                                       │           (unique keys = no duplicates,
                                       settle.py ──────┤            collection_runs table = health)
                                       paper.py  ──────┤  (forward paper trades, gated by risk.py)
                                       research.py ────┘  (registry of every experiment + results)
                                                       │
                                               export_site.py ─> web/public/data/*.json
                                                       │
                                     web/ (Vite + React + TypeScript, lightweight-charts)
                                     static site, custom backtests run in the browser
```

- **Store**: SQLite, one file. Tables: `market_snapshots` (unique on ticker + recorded_at), `nowcasts`,
  `settlements`, `collection_runs` (started, finished, status, counts, errors), `paper_trades`, `experiments`.
- **Ingest** is idempotent: re-running it on the same raw files adds nothing.
- **Health**: expected one run per day; any day with no successful run shows as a missed period.
- **Paper trading**: $10,000 simulated account per strategy. Entry at the recorded ask plus Kalshi's taker
  fee, exit at settlement (or marked to the recorded bid while open). Every proposal goes through `risk.check`.
  ETF trend paper portfolio rebalances monthly at the close after month end.
- **Custom backtests**: the ETF backtester and the Kalshi rule tests are small enough to run in the browser.
  A TypeScript port is tested against numbers produced by the Python code, so the two can't drift.

## 4. Dashboard sections

1. Overview: paper equity, P&L (day / week / month / all), open and closed trades, win rate, max drawdown,
   Sharpe (only once there are enough days to mean anything), exposure vs risk limits, data freshness.
2. Markets: Kalshi CPI, payrolls and unemployment, Fed rate (implied rate path from bracket prices),
   with price history from recorded snapshots, model probability where a model exists, and signal reasoning.
3. ETF trend: current signals and weights, equity curve vs SPY, 60/40, equal weight.
4. Research: every experiment with result, CI, verdict (edge / no edge / inconclusive), trial count,
   holdout status; backtest runner with parameters (lookback, cost, slippage, universe, dates).
5. Paper trading: trade blotter, open positions, realized and unrealized P&L, forward results only.
6. System health: last successful collection, run history, missed days, errors.
7. Stocks and crypto: listed as not started, with the hypotheses to test first. No fake data.

## 5. Phases

1. Data layer: store, ingest, settle, health, tests.
2. Paper trading engine and research registry, tests.
3. Static export and the web app (dark, responsive, sidebar, charts), browser backtester with parity tests.
4. Automation and deployment (see section 6), notifications, CI running both test suites.
5. Docs: README, architecture, methodology, how to recover.

## 6. Deployment (needs Collin's choice)

Recommended: **GitHub Actions + GitHub Pages, private data, $0, no card**.
- A scheduled GitHub Actions job runs the same recorder in the cloud daily, so the laptop can be off.
  The laptop task stays as a backup; ingest drops duplicates.
- Collected data lives in a separate **private** repo (`apex-data`), so the public code repo never holds it.
- The site is a static page on GitHub Pages. Its data files are encrypted (AES-256-GCM, key from a passphrase
  via PBKDF2), so the page works on any device after you type the passphrase once, and anyone else sees
  only ciphertext. No server, no API keys exposed: Kalshi's public data needs no key at all.
- Failure notifications: GitHub emails you when a scheduled job fails; the dashboard shows an alert banner.
- Cost: public-repo Actions minutes are free; the private data repo uses ~3 min/day of the 2,000 free minutes.

Alternative: Cloudflare Pages + Cloudflare Access (real email-code login, free for under 50 users,
but Cloudflare asks for a payment card at signup).
Alternative: fully public site (simplest, best for a résumé link, but anyone can see the paper trades).
