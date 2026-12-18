// Research analytics computed in the browser from the exported data: monthly tables, rolling
// statistics, correlations, parameter sensitivity, walk-forward selection, regimes, and forecast
// diagnostics. Each function is pure and covered by analytics.test.ts.

import { runWeights, trendWeights } from "./backtest";
import { mean, stdev } from "./stats";
import type { BacktestInputs, KalshiRow } from "./types";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/* ---------- monthly table ---------- */

export type MonthlyTable = { years: string[]; months: string[]; cell: (number | null)[][]; yearTotal: number[] };

/** Arrange monthly returns into a year x month grid; the year column compounds that year's months. */
export function monthlyTable(dates: string[], returns: number[]): MonthlyTable {
  const byYear = new Map<string, (number | null)[]>();
  dates.forEach((d, i) => {
    const y = d.slice(0, 4);
    const m = Number(d.slice(5, 7)) - 1;
    if (!byYear.has(y)) byYear.set(y, Array(12).fill(null));
    byYear.get(y)![m] = returns[i];
  });
  const years = [...byYear.keys()].sort();
  const cell = years.map((y) => byYear.get(y)!);
  const yearTotal = cell.map((row) => row.reduce<number>((a, r) => (r === null ? a : (1 + a) * (1 + r) - 1), 0));
  return { years, months: MONTHS, cell, yearTotal };
}

/* ---------- rolling ---------- */

/** Rolling annualized Sharpe of excess returns and rolling annualized volatility, monthly data. */
export function rolling(dates: string[], returns: number[], rf: number[], window: number) {
  const sharpe: [string, number][] = [];
  const vol: [string, number][] = [];
  for (let i = window - 1; i < returns.length; i++) {
    const r = returns.slice(i - window + 1, i + 1);
    const ex = r.map((x, k) => x - rf[i - window + 1 + k]);
    const sd = stdev(ex);
    sharpe.push([dates[i], sd ? (mean(ex) / sd) * Math.sqrt(12) : 0]);
    vol.push([dates[i], stdev(r) * Math.sqrt(12)]);
  }
  return { sharpe, vol };
}

/* ---------- correlation ---------- */

export function correlation(a: number[], b: number[]): number {
  const ma = mean(a);
  const mb = mean(b);
  let num = 0;
  let da = 0;
  let db = 0;
  for (let i = 0; i < a.length; i++) {
    num += (a[i] - ma) * (b[i] - mb);
    da += (a[i] - ma) ** 2;
    db += (b[i] - mb) ** 2;
  }
  return da && db ? num / Math.sqrt(da * db) : 0;
}

/** Pairwise correlations of monthly returns for the given tickers over [start, end] (YYYY-MM). */
export function correlationMatrix(etf: BacktestInputs["etf"], tickers: string[], start: string, end: string) {
  const idx = etf.dates.map((d, i) => [d.slice(0, 7), i] as const).filter(([m, i]) => i > 0 && m >= start && m <= end).map(([, i]) => i);
  const rets = tickers.map((t) => idx.map((i) => etf.prices[t][i] / etf.prices[t][i - 1] - 1));
  return { tickers, months: idx.length, m: tickers.map((_, i) => tickers.map((__, j) => correlation(rets[i], rets[j]))) };
}

/* ---------- trend returns by lookback ---------- */

function matrix(etf: BacktestInputs["etf"]) {
  const cols = Object.keys(etf.prices);
  return { cols, prices: etf.dates.map((_, t) => cols.map((c) => etf.prices[c][t])) };
}

/** Net monthly trend-following returns for several lookbacks, aligned to etf.dates (null before enough history). */
export function trendReturnsByLookback(etf: BacktestInputs["etf"], lookbacks: number[], costBp: number, universe = etf.universe) {
  const { cols, prices } = matrix(etf);
  const cashIdx = cols.indexOf(etf.cash);
  const risky = universe.map((s) => cols.indexOf(s)).filter((j) => j >= 0);
  const byL: Record<number, (number | null)[]> = {};
  for (const L of lookbacks) byL[L] = runWeights(prices, trendWeights(prices, cashIdx, risky, L), costBp / 1e4);
  const rf = etf.dates.map((_, t) => (t === 0 ? null : prices[t][cashIdx] / prices[t - 1][cashIdx] - 1));
  const spy = cols.indexOf("SPY");
  const spyRet = etf.dates.map((_, t) => (t === 0 ? null : prices[t][spy] / prices[t - 1][spy] - 1));
  return { dates: etf.dates, byL, rf, spyRet };
}

export const annSharpe = (r: number[], rf: number[]) => {
  const ex = r.map((x, i) => x - rf[i]);
  const sd = stdev(ex);
  return sd ? (mean(ex) / sd) * Math.sqrt(12) : 0;
};
export const cagr = (r: number[]) => r.reduce((w, x) => w * (1 + x), 1) ** (12 / r.length) - 1;

/* ---------- sensitivity ---------- */

/** Sharpe of the trend rule over a grid of lookbacks x costs, all on the same months (the window
 *  where the longest lookback has history), so cells are comparable. */
export function sensitivityGrid(etf: BacktestInputs["etf"], lookbacks: number[], costs: number[], start: string, end: string, universe = etf.universe) {
  const first = Math.max(...lookbacks) + 1; // first index where every lookback has a held weight
  const cells: number[][] = [];
  let months = 0;
  for (const c of costs) {
    const { byL, rf, dates } = trendReturnsByLookback(etf, lookbacks, c, universe);
    const keep = dates.map((d, t) => t >= first && d.slice(0, 7) >= start && d.slice(0, 7) <= end);
    cells.push(lookbacks.map((L) => {
      const r = byL[L].filter((_, t) => keep[t]) as number[];
      const f = rf.filter((_, t) => keep[t]) as number[];
      months = r.length;
      return annSharpe(r, f);
    }));
  }
  return { lookbacks, costs, cells, months };
}

/* ---------- walk-forward ---------- */

export type WalkStep = { from: string; to: string; chosen: number; trainSharpe: number; testSharpe: number; fixedTestSharpe: number };

/** Re-pick the lookback every `test` months using only the previous `train` months, then trade it
 *  for the next `test` months. Compares the stitched out-of-sample record with a fixed lookback. */
export function walkForward(etf: BacktestInputs["etf"], candidates: number[], fixed: number, train: number, test: number, costBp: number) {
  const all = [...new Set([...candidates, fixed])];
  const { dates, byL, rf } = trendReturnsByLookback(etf, all, costBp);
  const T = dates.length;
  const start = Math.max(...all) + 1;
  const steps: WalkStep[] = [];
  const oos: number[] = [];
  const fixedR: number[] = [];
  const rfR: number[] = [];
  const oosDates: string[] = [];
  for (let s = start + train; s < T; s += test) {
    const trainIdx = Array.from({ length: train }, (_, k) => s - train + k);
    const testIdx = Array.from({ length: Math.min(test, T - s) }, (_, k) => s + k);
    const score = (L: number, idx: number[]) => annSharpe(idx.map((t) => byL[L][t] as number), idx.map((t) => rf[t] as number));
    let best = candidates[0];
    let bestScore = -Infinity;
    for (const L of candidates) {
      const sc = score(L, trainIdx);
      if (sc > bestScore + 1e-12) {
        best = L;
        bestScore = sc;
      }
    }
    for (const t of testIdx) {
      oos.push(byL[best][t] as number);
      fixedR.push(byL[fixed][t] as number);
      rfR.push(rf[t] as number);
      oosDates.push(dates[t]);
    }
    steps.push({
      from: dates[testIdx[0]].slice(0, 7), to: dates[testIdx[testIdx.length - 1]].slice(0, 7), chosen: best, trainSharpe: bestScore,
      testSharpe: testIdx.length > 2 ? score(best, testIdx) : NaN, fixedTestSharpe: testIdx.length > 2 ? score(fixed, testIdx) : NaN,
    });
  }
  return {
    steps, dates: oosDates, oos, fixed: fixedR, rf: rfR,
    summary: {
      months: oos.length,
      oosSharpe: oos.length > 2 ? annSharpe(oos, rfR) : NaN,
      fixedSharpe: fixedR.length > 2 ? annSharpe(fixedR, rfR) : NaN,
      avgTrainSharpe: mean(steps.map((s) => s.trainSharpe)),
      oosCagr: oos.length ? cagr(oos) : NaN,
      fixedCagr: fixedR.length ? cagr(fixedR) : NaN,
    },
  };
}

/* ---------- regimes ---------- */

export type Regime = { name: string; months: number; trendAvg: number; spyAvg: number; trendSharpe: number | null; spySharpe: number | null; hit: number };

/** Label each month with SPY's trailing 12-month trend (up/down) and trailing 12-month volatility
 *  (above/below its full-sample median), known at the start of the month, then compare the
 *  trend rule and SPY in each regime. */
export function regimes(etf: BacktestInputs["etf"], lookback: number, costBp: number) {
  const { dates, byL, rf, spyRet } = trendReturnsByLookback(etf, [lookback], costBp);
  const spy = etf.prices["SPY"];
  const vol12: (number | null)[] = dates.map((_, t) => (t < 13 ? null : stdev(spyRet.slice(t - 11, t + 1) as number[]) * Math.sqrt(12)));
  const known = vol12.filter((v): v is number => v !== null).sort((a, b) => a - b);
  const medVol = known[Math.floor(known.length / 2)];
  const buckets = new Map<string, { tr: number[]; sp: number[]; rf: number[] }>();
  const labels: [string, string][] = [];
  for (let t = 13; t < dates.length; t++) {
    const tr = byL[lookback][t];
    if (tr === null) continue;
    // Information available at the end of month t-1 decides the regime of month t.
    const up = spy[t - 1] / spy[t - 13] - 1 > 0;
    const v = vol12[t - 1];
    if (v === null) continue;
    const name = `${up ? "Uptrend" : "Downtrend"}, ${v > medVol ? "high vol" : "low vol"}`;
    labels.push([dates[t], name]);
    if (!buckets.has(name)) buckets.set(name, { tr: [], sp: [], rf: [] });
    const b = buckets.get(name)!;
    b.tr.push(tr);
    b.sp.push(spyRet[t] as number);
    b.rf.push(rf[t] as number);
  }
  const order = ["Uptrend, low vol", "Uptrend, high vol", "Downtrend, low vol", "Downtrend, high vol"];
  const out: Regime[] = order.filter((n) => buckets.has(n)).map((name) => {
    const b = buckets.get(name)!;
    return {
      name, months: b.tr.length, trendAvg: mean(b.tr), spyAvg: mean(b.sp),
      trendSharpe: b.tr.length > 5 ? annSharpe(b.tr, b.rf) : null, spySharpe: b.sp.length > 5 ? annSharpe(b.sp, b.rf) : null,
      hit: b.tr.filter((x, i) => x > b.sp[i]).length / b.tr.length,
    };
  });
  return { regimes: out, labels, medianVol: medVol };
}

/* ---------- forecast diagnostics (Kalshi CPI, development months only) ---------- */

export type Forecaster = "mid" | "avg12" | "last" | "nowcast";
export const FORECASTER_LABEL: Record<Forecaster, string> = {
  mid: "Kalshi market price", avg12: "12-month average model", last: "Last-month model", nowcast: "Cleveland Fed nowcast model",
};

/** Brier score and signed errors for each forecaster, on the rows where every chosen forecaster has a value. */
export function forecastErrors(rows: KalshiRow[], horizon: 1 | 24, forecasters: Forecaster[]) {
  const sub = rows.filter((r) => r.h === horizon && forecasters.every((f) => r[f] !== null && r[f] !== undefined));
  const out = forecasters.map((f) => {
    const err = sub.map((r) => (r[f] as number) - r.y);
    return { f, label: FORECASTER_LABEL[f], n: err.length, brier: err.length ? mean(err.map((e) => e * e)) : NaN, bias: err.length ? mean(err) : NaN, errors: err };
  });
  return { rows: sub, out };
}

/** Calibration bins (10 equal-width buckets) of one forecaster on the same rows. */
export function calibrationBins(rows: KalshiRow[], f: Forecaster, bins = 10) {
  const b = Array.from({ length: bins }, () => ({ sum: 0, hits: 0, n: 0 }));
  for (const r of rows) {
    const p = r[f];
    if (p === null || p === undefined) continue;
    const i = Math.min(bins - 1, Math.floor(p * bins));
    b[i].sum += p;
    b[i].hits += r.y;
    b[i].n++;
  }
  return b.filter((x) => x.n > 0).map((x) => ({ x: x.sum / x.n, y: x.hits / x.n, n: x.n }));
}
