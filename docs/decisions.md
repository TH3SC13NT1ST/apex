# Decisions

- 2026-12-18: Risk limits live only in `src/risk.py` (RiskLimits). Strategies cannot change them.
  Changing a limit requires a written reason here before any new results are looked at.
- 2026-12-18: CPI holdout = Kalshi CPI events closing on/after 2025-09-01. Not opened yet.
- 2026-12-18: No live trading or live-account connection without Collin's explicit written OK (gate G5).
