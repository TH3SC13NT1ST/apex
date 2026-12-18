# APEX research log

## 2026-12-04

- Step 1: project set up; first pull of settled KXCPI markets.
- Step 1 result: 508 settled KXCPI markets across 63 monthly events (231 yes, 277 no). Newest archived month: Aug 2026.
- Step 2 result (bid/ask midpoint from the last finished hourly candle):
  - T-24h: 405 markets, Brier = 0.0807 (103 skipped: 52 had no candles at all, 51 had no finished candle yet 24h before close)
  - T-1h: 456 markets, Brier = 0.0712 (52 skipped: no candles at all)
  - T-1h beats T-24h, as expected: the market knows more closer to the release.
  - Check row KXCPI-26JUN-T-0.3 at T-1h: bid 0.92 / ask 0.94, mid 0.93, outcome 0 (a confident miss, adds ~0.86 to the sum).

## 2026-12-17

- Step 3.1 (calibration table, `src/calibration.py`): Kalshi is well calibrated where most markets sit.
  - 0-10% bucket: priced 3%, happened 1% (129 markets at T-24h, 158 at T-1h).
  - 90-100% bucket: priced 97%, happened 97-98% (111 and 147 markets).
  - Biggest gap: 20-30% at T-1h, priced 24%, happened 6% (1 of 17). With a true 24% chance,
    1 or fewer of 17 happens about 6% of the time, and there are 20 buckets, so this is likely noise.
- Step 3.2 (chart, `src/plot_calibration.py` -> `reports/calibration.png`): both horizons hug the diagonal;
  the wiggles are all in the middle buckets that have only 11-22 markets each.
- Step 3.3 (naive baselines, `src/baseline.py`): forecasts built only from CPI prints public before each
  snapshot (first-release values from Kalshi's `expiration_value`), turned into bracket probabilities with
  a normal curve. Same rows for every forecaster; needs 12 months of history, so 51 months are scored.
  - T-24h (352 markets): Kalshi 0.0775, last-month 0.2016, 12-month average 0.1985, coin flip 0.25.
  - T-1h (403 markets): Kalshi 0.0681, last-month 0.1879, 12-month average 0.1816.
  - Kalshi beats both baselines; month-clustered bootstrap 95% CIs of the gap are all far above zero
    (about +0.08 to +0.18). Past CPI alone is nowhere near the market.
  - Data flag: BLS published no October 2025 CPI (shutdown), yet the archive shows KXCPI-25OCT settled
    at 0.2. Excluded from baseline history; how Kalshi settled it is still unverified.
- Step 3.4 (paper P&L after fees, `src/trade_check.py`): buy at the quoted ask / (1 - bid) plus the
  standard taker fee round_up(0.07*P*(1-P)). One contract per trade, no depth, so this is optimistic.
  - Trading the 12-month-average model's disagreements: loses ~6-8 cents per contract (CIs below zero).
  - Fading longshots (buy NO when YES is 5-20%): wins 87-93% of the time but averages about 0 cents
    per contract (CI roughly -9 to +6). A high win rate is not an edge: the few losses cost ~90 cents each.
- G2 status: market calibration measured, naive baseline scored. Still open for G2: the backtester that
  reproduces a published result (ETF trend following).
- Conclusion so far: no tested rule has an edge over Kalshi CPI prices after fees. Next is a model with
  information the market might underuse (Cleveland Fed nowcast, consensus), tested on a locked holdout.
