// In-browser research lab. A line-by-line port of src/backtest.py and src/trade_check.py;
// web/src/lib/backtest.test.ts checks it reproduces numbers produced by the Python code.

import { deflatedSharpe, drawdownSeries, maxDrawdown, mean, quantile, rng, stdev } from "./stats";
import type { BacktestInputs, KalshiRow } from "./types";

// ---------------- ETF backtester ----------------

export type EtfParams = {
  lookback: number; // months
  costBp: number; // per $ traded (spread + commission)
  slippageBp: number; // extra, per $ traded
  universe: string[]; // risky ETFs to include
  start: string; // first month to evaluate (YYYY-MM)
  end: string; // last month to evaluate (YYYY-MM)
  split: string | null; // out-of-sample starts this month, or null
};

export type Series = { dates: string[]; returns: number[] };
type Weights = (number | null)[][]; // [t][asset]

function pctChange(x: number[]): (number | null)[] {
  return x.map((v, i) => (i === 0 ? null : v / x[i - 1] - 1));
}

/** Trend weights known at each month end; null rows before there is enough history. */
export function trendWeights(prices: number[][], cashIdx: number, risky: number[], lookback: number): Weights {
  const T = prices.length;
  return Array.from({ length: T }, (_, t) => {
    if (t < lookback) return prices[0].map(() => null);
    const past = (j: number) => prices[t][j] / prices[t - lookback][j] - 1;
    const w = prices[0].map(() => 0);
    let on = 0;
    for (const j of risky) {
      if (past(j) > past(cashIdx)) {
        w[j] = 1 / risky.length;
        on++;
      }
    }
    w[cashIdx] = 1 - on / risky.length;
    return w;
  });
}

export function fixedWeights(T: number, nAssets: number, mix: Record<number, number>): Weights {
  return Array.from({ length: T }, () => Array.from({ length: nAssets }, (_, j) => mix[j] ?? 0));
}

/** Net monthly returns: weights decided at t earn month t+1 (the look-ahead guard), minus costs on turnover. */
export function runWeights(prices: number[][], weights: Weights, cost: number): (number | null)[] {
  const T = prices.length;
  const n = prices[0].length;
  const rets = Array.from({ length: n }, (_, j) => pctChange(prices.map((r) => r[j])));
  const out: (number | null)[] = [];
  for (let t = 0; t < T; t++) {
    const held = t > 0 ? weights[t - 1] : null;
    if (!held || held.some((w) => w === null) || t === 0) {
      out.push(null);
      continue;
    }
    let gross = 0;
    for (let j = 0; j < n; j++) gross += (held[j] as number) * (rets[j][t] as number);
    // pandas: held.diff() on the first held row is all-NaN and .sum() skips NaN, so that turnover is 0.
    const prev = t > 1 ? weights[t - 2] : null;
    let turnover = 0;
    if (prev && !prev.some((w) => w === null)) {
      for (let j = 0; j < n; j++) turnover += Math.abs((held[j] as number) - (prev[j] as number));
    }
    out.push(gross - cost * turnover);
  }
  return out;
}

export type Stats = { CAGR: number; vol: number; Sharpe: number; maxDD: number; worst_month: number; months: number };

export function stats(r: number[], rf: number[]): Stats {
  const years = r.length / 12;
  let w = 1;
  const wealth = r.map((x) => (w *= 1 + x));
  const excess = r.map((x, i) => x - rf[i]);
  return {
    CAGR: wealth[wealth.length - 1] ** (1 / years) - 1,
    vol: stdev(r) * Math.sqrt(12),
    Sharpe: (mean(excess) / stdev(excess)) * Math.sqrt(12),
    maxDD: maxDrawdown(wealth),
    worst_month: Math.min(...r),
    months: r.length,
  };
}

/** 95% interval for Sharpe(a) - Sharpe(b), resampling 12-month blocks (same method as backtest.py). */
export function bootstrapSharpeDiff(a: number[], b: number[], rf: number[], n = 2000, block = 12, seed = 0): [number, number] {
  const ea = a.map((x, i) => x - rf[i]);
  const eb = b.map((x, i) => x - rf[i]);
  const T = ea.length;
  const rand = rng(seed);
  const out: number[] = [];
  const sr = (x: number[]) => (mean(x) / stdev(x)) * Math.sqrt(12);
  for (let k = 0; k < n; k++) {
    const xa: number[] = [];
    const xb: number[] = [];
    while (xa.length < T) {
      const s = Math.floor(rand() * (T - block));
      for (let i = s; i < s + block && xa.length < T; i++) {
        xa.push(ea[i]);
        xb.push(eb[i]);
      }
    }
    out.push(sr(xa) - sr(xb));
  }
  out.sort((x, y) => x - y);
  return [quantile(out, 0.025), quantile(out, 0.975)];
}

export type EtfResult = {
  dates: string[];
  strategies: Record<string, { returns: number[]; wealth: number[]; drawdown: number[]; stats: Stats; oos?: Stats; is?: Stats }>;
  sharpeDiffCi: Record<string, [number, number]>;
  deflated: ReturnType<typeof deflatedSharpe>;
  avgCash: number;
};

export function runEtf(input: BacktestInputs["etf"], p: EtfParams, trials: number): EtfResult {
  const cols = Object.keys(input.prices);
  const prices = input.dates.map((_, t) => cols.map((c) => input.prices[c][t]));
  const cashIdx = cols.indexOf(input.cash);
  const risky = p.universe.map((s) => cols.indexOf(s)).filter((j) => j >= 0);
  if (!risky.length) throw new Error("Pick at least one ETF.");
  const cost = (p.costBp + p.slippageBp) / 1e4;

  // Same as backtest.main(): start where the trend has full lookback history.
  const tw = trendWeights(prices, cashIdx, risky, p.lookback);
  const first = tw.findIndex((w) => w.every((x) => x !== null));
  const P = prices.slice(first);
  const D = input.dates.slice(first);
  const W = tw.slice(first);
  const T = P.length;
  const spy = cols.indexOf("SPY");
  const ief = cols.indexOf("IEF");
  const ew: Record<number, number> = {};
  risky.forEach((j) => (ew[j] = 1 / risky.length));
  const raw: Record<string, (number | null)[]> = {
    "trend": runWeights(P, W, cost),
    "equal-weight hold": runWeights(P, fixedWeights(T, cols.length, ew), cost),
    "60/40 SPY/IEF": runWeights(P, fixedWeights(T, cols.length, { [spy]: 0.6, [ief]: 0.4 }), cost),
    "SPY only": runWeights(P, fixedWeights(T, cols.length, { [spy]: 1 }), cost),
  };
  const rfAll = pctChange(P.map((r) => r[cashIdx]));
  const keep = D.map((d, t) => raw["trend"][t] !== null && d.slice(0, 7) >= p.start && d.slice(0, 7) <= p.end);
  const dates = D.filter((_, t) => keep[t]);
  if (dates.length < 13) throw new Error("Pick a date range with at least 13 months after the lookback.");
  const rf = rfAll.filter((_, t) => keep[t]) as number[];
  const strategies: EtfResult["strategies"] = {};
  for (const [name, r] of Object.entries(raw)) {
    const returns = r.filter((_, t) => keep[t]) as number[];
    let w = 1;
    const wealth = returns.map((x) => (w *= 1 + x));
    const entry: EtfResult["strategies"][string] = { returns, wealth, drawdown: drawdownSeries(wealth), stats: stats(returns, rf) };
    if (p.split) {
      const cut = dates.findIndex((d) => d.slice(0, 7) >= p.split!);
      if (cut > 12 && dates.length - cut > 12) {
        entry.is = stats(returns.slice(0, cut), rf.slice(0, cut));
        entry.oos = stats(returns.slice(cut), rf.slice(cut));
      }
    }
    strategies[name] = entry;
  }
  const sharpeDiffCi: Record<string, [number, number]> = {};
  for (const other of ["equal-weight hold", "60/40 SPY/IEF", "SPY only"]) {
    sharpeDiffCi[other] = bootstrapSharpeDiff(strategies["trend"].returns, strategies[other].returns, rf);
  }
  const excess = strategies["trend"].returns.map((x, i) => x - rf[i]);
  const cashW = W.filter((_, t) => keep[t]).map((w) => w[cashIdx] as number);
  return { dates, strategies, sharpeDiffCi, deflated: deflatedSharpe(excess, trials), avgCash: mean(cashW) };
}

// ---------------- Kalshi rule lab ----------------

export function takerFee(price: number): number {
  return Math.ceil(Math.round(0.07 * price * (1 - price) * 100 * 1e6) / 1e6) / 100;
}

export type KalshiParams = {
  rule: "fade" | "model";
  horizon: 1 | 24;
  bandLo: number; // fade: YES mid lower bound
  bandHi: number; // fade: YES mid upper bound
  model: "avg12" | "last" | "nowcast";
  margin: number; // model: required edge after fees, in dollars
  split: string | null; // out-of-sample from this close date (YYYY-MM-DD)
};

export type KTrade = { event: string; close: string; side: "yes" | "no"; cost: number; pnl: number };

export function decide(r: KalshiRow, p: KalshiParams): "yes" | "no" | null {
  if (p.rule === "fade") return r.mid >= p.bandLo && r.mid <= p.bandHi ? "no" : null;
  const prob = r[p.model];
  if (prob === null || prob === undefined) return null;
  const yesCost = r.ask;
  const noCost = 1 - r.bid;
  if (yesCost > 0 && yesCost < 1 && prob - yesCost - takerFee(yesCost) > p.margin) return "yes";
  if (noCost > 0 && noCost < 1 && 1 - prob - noCost - takerFee(noCost) > p.margin) return "no";
  return null;
}

export function trade(r: KalshiRow, side: "yes" | "no"): KTrade {
  const price = side === "yes" ? r.ask : 1 - r.bid;
  const payout = side === "yes" ? r.y : 1 - r.y;
  return { event: r.event, close: r.close, side, cost: price, pnl: payout - price - takerFee(price) };
}

export type KSummary = { n: number; months: number; winRate: number; avgPnl: number; total: number; ci: [number, number] } | { n: 0 };

/** Month-clustered bootstrap of average P&L per contract (same method as trade_check.summarize). */
export function summarize(trades: KTrade[], nBoot = 2000, seed = 0): KSummary {
  if (!trades.length) return { n: 0 };
  const byEvent = new Map<string, number[]>();
  for (const t of trades) byEvent.set(t.event, [...(byEvent.get(t.event) ?? []), t.pnl]);
  const events = [...byEvent.keys()];
  const rand = rng(seed);
  const boots: number[] = [];
  for (let b = 0; b < nBoot; b++) {
    let s = 0;
    let c = 0;
    for (let k = 0; k < events.length; k++) {
      const pn = byEvent.get(events[Math.floor(rand() * events.length)])!;
      for (const v of pn) {
        s += v;
        c++;
      }
    }
    boots.push(s / c);
  }
  boots.sort((x, y) => x - y);
  const pnl = trades.map((t) => t.pnl);
  return {
    n: trades.length, months: events.length, winRate: pnl.filter((v) => v > 0).length / pnl.length,
    avgPnl: mean(pnl), total: pnl.reduce((a, b) => a + b, 0), ci: [quantile(boots, 0.025), quantile(boots, 0.975)],
  };
}

export function runKalshi(rows: KalshiRow[], p: KalshiParams) {
  const sub = rows.filter((r) => r.h === p.horizon);
  const trades = sub.flatMap((r) => {
    const s = decide(r, p);
    return s ? [trade(r, s)] : [];
  });
  trades.sort((a, b) => a.close.localeCompare(b.close));
  let cum = 0;
  const curve = trades.map((t) => [t.close, (cum += t.pnl)] as [string, number]);
  const res: { all: KSummary; is?: KSummary; oos?: KSummary; trades: KTrade[]; curve: [string, number][]; rows: number } = {
    all: summarize(trades), trades, curve, rows: sub.length,
  };
  if (p.split) {
    res.is = summarize(trades.filter((t) => t.close < p.split!));
    res.oos = summarize(trades.filter((t) => t.close >= p.split!));
  }
  return res;
}
