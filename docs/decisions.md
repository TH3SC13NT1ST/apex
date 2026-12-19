# Decisions

- 2026-12-18: Risk limits live only in `src/risk.py` (RiskLimits). Strategies cannot change them.
  Changing a limit requires a written reason here before any new results are looked at.
- 2026-12-18: CPI holdout = Kalshi CPI events closing on/after 2025-09-01. Not opened yet.
- 2026-12-18: No live trading or live-account connection without Collin's explicit written OK (gate G5).
- 2026-12-18: Paper-trading data collection started. Windows Task Scheduler task "APEX record live Kalshi prices"
  runs `scripts/record_live.cmd` daily at 7:00 AM Central (30 min before 8:30 ET releases; catches up if the
  laptop was off). Records all open KXCPI, KXCPICORE, KXPAYROLLS, KXU3, KXFED, KXFEDDECISION markets plus the
  Cleveland Fed CPI nowcast into data/live/ (~1 MB/day, not in Git, so back it up). Read-only GET calls only.
  To stop: `Unregister-ScheduledTask -TaskName "APEX record live Kalshi prices"`.
- 2026-12-18: Research dashboard built (docs/dashboard_plan.md). The daily task now runs the full pipeline
  (`src/pipeline.py --record --etf`): record, ingest into SQLite, settle, paper-trade, re-run research, export.
- 2026-12-18: Forward paper strategies frozen as v1 (`src/paper.py`): calibrated longshot fade on KXCPI/KXCPICORE
  (calibration from dev months only), nowcast disagreement on KXCPI (retired hypothesis, control), ETF trend 12m,
  SPY buy-and-hold benchmark. $10,000 simulated each. Kalshi strategies act only on markets closing within 48 hours
  (the range the history tests covered) and only on quotes under 5 minutes old. Changing a rule means a new version id.
- 2026-12-18: The browser backtest lab only receives CPI rows from development months, so the holdout stays unopened.
- 2026-12-19: Evolution Engine phase 1 (docs/evolution.md) on branch `evolution-engine`. Weekly research cycle,
  Windows task "APEX weekly research cycle", Sundays 9:00 AM Central (`scripts/evolution_weekly.cmd`). Champion for
  CPI bracket probabilities = Kalshi mid price (`market_mid_v1`). Challengers must pass a pre-registered dev gate
  (paired Brier, Holm across the cycle, no deterioration), then a forward gate on markets settling after they were
  frozen (4+ releases, 60+ contracts), then Collin's approval (`src/evolve.py approve`). Results are append-only and
  hash-chained in data/evolution/ledger/. The engine reads data/apex.db read-only and never touches paper strategies.
  To stop the schedule: `Unregister-ScheduledTask -TaskName "APEX weekly research cycle" -Confirm:$false`.
- 2026-12-19: Evolution Engine phase 2. New problems (core CPI, payrolls, unemployment, Fed funds target) use the
  same holdout boundary as CPI: events closing on or after 2025-09-01 are locked. Fixed before any of their prices
  were looked at, and holdout prices are not downloaded at all. Development data = Kalshi historical hourly candles,
  the last candle that ended by T-24h / T-1h. Automated fixes (`src/evolution/fixer.py`) run after the weekly cycle
  on their own branch, must pass independent validation (scope, regression test, full suite, the check re-run on real
  data, secrets scan) before a push, and are never merged without Collin's review. To stop them, delete the
  `evolve.py fix` line from `scripts/evolution_weekly.cmd`.
- 2026-12-19: Continuous recorder (`src/stream.py`, task "APEX continuous recorder") polls public Kalshi data every
  60 s and stores only changes. Automatic paper trading for frozen Evolution candidates ($250 each). Real-money path
  built but off: Collin's own `live.json`, empty strategy list by default, caps $5/order, $25/day, $250 total, STOP
  file. Collin asked for automatic real-money trading; per standing rules Claude does not switch it on or place orders.

## 2026-12-19: Run APEX on a free Google Cloud server

Collin approved moving the always-on work (recorder, daily pipeline, weekly research, dashboard) to a
Google Cloud e2-micro on the always-free tier, with a private `apex-data` GitHub repo for sync and
backup, Tailscale for private access, ntfy for alerts, and an hourly GitHub Actions watchdog in the data
repo. Oracle's free tier was rejected (it reclaims mostly idle machines), and GitHub Actions alone was
rejected because it can't run continuously and its schedules can be delayed. The Kalshi key and live settings
stay on the laptop; the server has no credentials and cannot trade real money. Code updates on the server
are manual (deploy/install.sh). Details: docs/cloud.md.
