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
