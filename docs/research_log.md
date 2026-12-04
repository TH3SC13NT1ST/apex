# APEX research log

## 2026-12-04

- Step 1: project set up; first pull of settled KXCPI markets.
- Step 1 result: 508 settled KXCPI markets across 63 monthly events (231 yes, 277 no). Newest archived month: Aug 2026.
- Step 2 result (bid/ask midpoint from the last finished hourly candle):
  - T-24h: 405 markets, Brier = 0.0807 (103 skipped: 52 had no candles at all, 51 had no finished candle yet 24h before close)
  - T-1h: 456 markets, Brier = 0.0712 (52 skipped: no candles at all)
  - T-1h beats T-24h, as expected: the market knows more closer to the release.
  - Check row KXCPI-26JUN-T-0.3 at T-1h: bid 0.92 / ask 0.94, mid 0.93, outcome 0 (a confident miss, adds ~0.86 to the sum).
  - TODO (Collin): one sentence on what these numbers mean.
