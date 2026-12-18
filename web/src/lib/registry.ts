// The experiment registry: every strategy and idea APEX has, with its hypothesis, current status,
// known weaknesses, and the written reason for that status. Text follows docs/research_log.md and
// docs/decisions.md; numbers shown next to it come from the exported data, never from this file.

export type RegStatus = "active" | "collecting" | "retired" | "untested" | "benchmark" | "measurement";

export const STATUS_LABEL: Record<RegStatus, string> = {
  active: "Active hypothesis",
  collecting: "Collecting evidence",
  retired: "Retired",
  untested: "Untested idea",
  benchmark: "Benchmark",
  measurement: "Measurement",
};
export const STATUS_TONE: Record<RegStatus, "good" | "warn" | "bad" | "info" | "accent" | "none"> = {
  active: "accent", collecting: "info", retired: "bad", untested: "none", benchmark: "none", measurement: "none",
};

export type RegEntry = {
  id: string;
  name: string;
  status: RegStatus;
  version: string;
  market: string;
  paperId?: string; // forward paper strategy, if one runs
  experiments: string[]; // research experiment ids
  hypothesis: string;
  rules: string[];
  costs: string;
  weaknesses: string[];
  decision: string;
  next: string;
  since: string;
};

export const REGISTRY: RegEntry[] = [
  {
    id: "etf-trend-12m",
    name: "ETF 12-month trend following",
    status: "active",
    version: "v1 (frozen 2026-12-18)",
    market: "ETFs",
    paperId: "etf_trend_12m_v1",
    experiments: ["etf_trend_12m"],
    hypothesis: "Holding each asset class only while its 12-month return beats cash avoids most of the deep drawdowns of buy-and-hold, at the cost of some return (Faber 2007; Moskowitz, Ooi & Pedersen 2012).",
    rules: [
      "Universe: SPY, EFA, EEM, VNQ, IEF, TLT, GLD, DBC; cash is SHY.",
      "At each month end, hold an equal 1/8 slice of every ETF whose trailing 12-month total return beats SHY's; the rest sits in SHY.",
      "Weights decided with data up to month t earn month t+1 (no look-ahead).",
    ],
    costs: "10 bp of every dollar traded (spread plus commission), charged in the backtest and in paper trading.",
    weaknesses: [
      "The ETF list was chosen knowing these funds survived to today (mild survivorship bias).",
      "It is a famous, published rule; any edge may have been arbitraged away since publication.",
      "Sharpe difference vs SPY, 60/40 and equal-weight is not statistically significant (block-bootstrap intervals include zero).",
      "Gives up a lot of return in long bull markets (backtest CAGR about 4.8% vs about 10.7% for SPY).",
      "Monthly signals can whipsaw around turning points.",
    ],
    decision: "Continue investigating as a risk-control tool, not a return booster. The backtest reproduces the published pattern (much smaller drawdowns), but the deflated Sharpe ratio is below the usual 95% bar, so it is not evidence of skill.",
    next: "Accumulate forward paper months. Compare forward drawdowns and turnover with the backtest's ranges.",
    since: "2026-12-18",
  },
  {
    id: "kalshi-fade",
    name: "Calibrated longshot fade (CPI)",
    status: "collecting",
    version: "v1 (frozen 2026-12-18)",
    market: "Kalshi CPI and core CPI",
    paperId: "kalshi_calibrated_fade_v1",
    experiments: ["cpi_rule_fade_longshots", "kalshi_calibration"],
    hypothesis: "Cheap YES contracts (longshots) on CPI brackets settle YES less often than their price says, so buying NO pays after fees when the calibrated probability clears the cost.",
    rules: [
      "Calibration table from development months only (5¢ bins, shrunk toward the price with weight 20).",
      "Only contracts whose YES midpoint is in the 5-20% longshot band.",
      "Buy NO when the calibrated NO probability is above the NO cost plus the taker fee (any positive expected edge).",
      "Only markets that close within 48 hours, only quotes under 5 minutes old, capped at the size shown on the book.",
      "Risk engine: 2% per position, 10% per event, 3% daily / 6% weekly loss stops, no averaging down.",
    ],
    costs: "Kalshi taker fee round_up(0.07 × C × P × (1 − P)) per order, and the full bid/ask spread (fills at the ask or 1 − bid).",
    weaknesses: [
      "High win rate, thin edge: historically it wins about 87-93% of the time, but the few losses cost about 90¢ each.",
      "All brackets in a month depend on one CPI print, so the effective sample is the number of months (about 60), not contracts.",
      "Historical 95% interval of average P&L is roughly −9¢ to +6¢ per contract: it includes zero.",
      "Fills assume the quoted size was available; real fills would be slightly worse.",
    ],
    decision: "Inconclusive in history, so it runs forward on paper with frozen rules to collect independent evidence. It is not considered profitable.",
    next: "Score forward fills on release mornings. Gate G4 needs 300+ resolved forecasts before any judgement.",
    since: "2026-12-18",
  },
  {
    id: "nowcast-disagreement",
    name: "Cleveland Fed nowcast disagreement (CPI)",
    status: "retired",
    version: "v1 (tracked forward as a control)",
    market: "Kalshi CPI",
    paperId: "cpi_nowcast_disagreement_v1",
    experiments: ["cpi_nowcast_model", "cpi_nowcast_rule"],
    hypothesis: "The Cleveland Fed's daily CPI nowcast holds information Kalshi traders underuse, so trading where the two disagree pays after fees.",
    rules: [
      "Bracket probabilities from a normal curve around the nowcast, sigma from its own past misses (MAE about 0.13 pp).",
      "Trade when the model probability beats the cost by more than 5¢ after fees.",
    ],
    costs: "Kalshi taker fee plus the full spread.",
    weaknesses: [
      "On development months the nowcast's Brier score is worse than Kalshi's (T-1h difference interval [+0.004, +0.051]).",
      "The nowcast is free and public, so traders already price it in, along with more information.",
    ],
    decision: "Retired at gate G3 (no-go). It still runs forward on paper as a control so its live record can be compared with history. The CPI holdout was not opened for it.",
    next: "None planned. A redesigned model would need a new written hypothesis before touching the holdout.",
    since: "2026-12-18",
  },
  {
    id: "naive-baselines",
    name: "Naive CPI baselines (last month, 12-month average)",
    status: "retired",
    version: "research only",
    market: "Kalshi CPI",
    experiments: ["cpi_baseline_last", "cpi_baseline_avg12"],
    hypothesis: "Past CPI prints alone forecast the next print well enough to compete with the market.",
    rules: ["Normal curve around last month's print or the 12-month average, scored with the Brier score on the same rows as Kalshi."],
    costs: "None (forecast comparison).",
    weaknesses: ["Uses no information beyond past prints."],
    decision: "Retired: Brier about 0.18-0.20 vs Kalshi's 0.068-0.078. Kalshi is far better, with intervals well clear of zero.",
    next: "Kept as reference points for future models.",
    since: "2026-12-17",
  },
  {
    id: "avg12-rule",
    name: "Trade the 12-month-average model's disagreements",
    status: "retired",
    version: "research only",
    market: "Kalshi CPI",
    experiments: ["cpi_rule_avg12"],
    hypothesis: "Where the naive model disagrees with the market, the market is wrong often enough to pay after fees.",
    rules: ["Buy the side the model favors when its edge after the taker fee exceeds a margin."],
    costs: "Kalshi taker fee plus the full spread.",
    weaknesses: ["The underlying model is much worse than the market."],
    decision: "Retired: loses about 6-8¢ per contract after fees, with intervals below zero.",
    next: "None.",
    since: "2026-12-17",
  },
  {
    id: "spy-benchmark",
    name: "SPY buy and hold",
    status: "benchmark",
    version: "v1",
    market: "ETFs",
    paperId: "etf_spy_hold_v1",
    experiments: [],
    hypothesis: "Not a hypothesis: the yardstick every forward strategy is compared with.",
    rules: ["Buy SPY once with the full $10,000 and hold."],
    costs: "10 bp on the opening purchase.",
    weaknesses: [],
    decision: "Benchmark.",
    next: "—",
    since: "2026-12-18",
  },
  {
    id: "kalshi-calibration",
    name: "Kalshi CPI calibration",
    status: "measurement",
    version: "research",
    market: "Kalshi CPI",
    experiments: ["kalshi_calibration"],
    hypothesis: "Measures how well market prices match outcome frequencies. Not a trading idea, so it isn't counted as a trial.",
    rules: ["Bucket prices 24 hours and 1 hour before close; compare average price with the share that settled YES."],
    costs: "None.",
    weaknesses: ["Middle buckets hold only 11-22 markets each, so their wiggles are mostly noise."],
    decision: "Market is well calibrated where most markets sit (Brier 0.068 at T-1h).",
    next: "Re-measure as forward markets settle.",
    since: "2026-12-17",
  },
  {
    id: "forward-cpi-scoring",
    name: "Forward CPI forecast scoring",
    status: "collecting",
    version: "running",
    market: "Kalshi CPI",
    experiments: ["forward_cpi_scoring"],
    hypothesis: "Scores recorded forecasts against outcomes as live markets settle, so no result depends on history alone.",
    rules: ["Every daily snapshot is kept; once a market settles, the forecast recorded before it is scored."],
    costs: "None.",
    weaknesses: ["Slow: roughly 20-40 resolving brackets a month across the recorded series."],
    decision: "Collecting. Gate G4 needs 300+ resolved forecasts, around mid-2027 at the earliest.",
    next: "Keep the daily collector running every day.",
    since: "2026-12-18",
  },
  {
    id: "stock-momentum",
    name: "Cross-sectional stock momentum",
    status: "untested",
    version: "—",
    market: "US stocks",
    experiments: [],
    hypothesis: "Large US stocks with the best 12-1 month returns keep outperforming over the next month.",
    rules: ["Rank by 12-1 month return, hold the top decile, rebalance monthly."],
    costs: "To be modeled: commissions, spread, and market impact for small caps.",
    weaknesses: ["Needs survivorship-free constituent history (delisted stocks included), which APEX does not have yet."],
    decision: "Not started. Bar to clear: reproduce the published long-short spread within its confidence band before trusting any variant.",
    next: "Find a free survivorship-free data source.",
    since: "—",
  },
  {
    id: "crypto-trend",
    name: "Crypto time-series trend",
    status: "untested",
    version: "—",
    market: "Crypto",
    experiments: [],
    hypothesis: "The same trend rule used on ETFs reduces drawdowns on BTC and ETH.",
    rules: ["12-month (and shorter) trend filter versus cash, with exchange fees and funding costs."],
    costs: "To be modeled: exchange fees, spreads, funding.",
    weaknesses: ["About ten years of history means wide intervals; every lookback tried must be counted as a trial."],
    decision: "Not started.",
    next: "Write the hypothesis in the research log before downloading any data.",
    since: "—",
  },
  {
    id: "high-count-kalshi",
    name: "High-count Kalshi series (weather and daily markets)",
    status: "untested",
    version: "—",
    market: "Kalshi (other)",
    experiments: [],
    hypothesis: "Series that settle daily give hundreds of independent outcomes a year, far more than monthly CPI, so calibration gaps can be tested with real power.",
    rules: ["Same calibration and model-vs-market tests as CPI."],
    costs: "Kalshi taker fee plus spread.",
    weaknesses: ["Needs the daily recorder extended to those series first."],
    decision: "Not started.",
    next: "Extend the collector, then write a hypothesis before looking at results.",
    since: "—",
  },
];

export const registryById = (id: string) => REGISTRY.find((r) => r.id === id || r.paperId === id);
