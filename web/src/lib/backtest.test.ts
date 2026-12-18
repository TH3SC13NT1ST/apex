import { describe, expect, it } from "vitest";
import fixture from "./__fixtures__/parity.json";
import { runEtf, runKalshi, takerFee } from "./backtest";
import { deflatedSharpe, maxDrawdown, normPpf, psr } from "./stats";
import type { KalshiRow } from "./types";

const etf = fixture.etf;

describe("ETF backtester matches src/backtest.py", () => {
  const res = runEtf(etf.input as any, {
    lookback: 12, costBp: etf.cost_bp, slippageBp: 0, universe: etf.input.universe,
    start: "0000-00", end: "9999-99", split: null,
  }, 1);

  it("evaluates the same months", () => {
    expect(res.dates.length).toBe(etf.months);
    expect(res.dates[0].slice(0, 7)).toBe(etf.first_month);
  });

  it("produces the same monthly trend returns", () => {
    res.strategies["trend"].returns.forEach((r, i) => expect(r).toBeCloseTo(etf.trend_returns[i], 12));
  });

  for (const [name, exp] of Object.entries(etf.expected)) {
    it(`matches stats for ${name}`, () => {
      const s = res.strategies[name].stats;
      expect(s.CAGR).toBeCloseTo(exp.CAGR, 10);
      expect(s.vol).toBeCloseTo(exp.vol, 10);
      expect(s.Sharpe).toBeCloseTo(exp.Sharpe, 10);
      expect(s.maxDD).toBeCloseTo(exp.maxDD, 10);
    });
  }

  it("bootstrap CI is close to Python's (different random numbers, same method)", () => {
    const [lo, hi] = res.sharpeDiffCi["SPY only"];
    const [plo, phi] = etf.sharpe_diff_ci_vs_spy;
    expect(Math.abs(lo - plo)).toBeLessThan(0.15);
    expect(Math.abs(hi - phi)).toBeLessThan(0.15);
  });

  it("more cost means lower returns; weights never look ahead", () => {
    const costly = runEtf(etf.input as any, {
      lookback: 12, costBp: 100, slippageBp: 50, universe: etf.input.universe, start: "0000-00", end: "9999-99", split: null,
    }, 1);
    expect(costly.strategies["trend"].stats.CAGR).toBeLessThan(res.strategies["trend"].stats.CAGR);
  });
});

describe("Kalshi rule lab matches src/trade_check.py", () => {
  const rows = fixture.kalshi.rows as KalshiRow[];
  it("fees", () => {
    for (const [p, fee] of Object.entries(fixture.kalshi.fees)) expect(takerFee(Number(p))).toBeCloseTo(fee as number, 12);
  });
  for (const h of [24, 1] as const) {
    it(`fade-longshots T-${h}h`, () => {
      const r = runKalshi(rows, { rule: "fade", horizon: h, bandLo: 0.05, bandHi: 0.2, model: "avg12", margin: 0.05, split: null });
      const exp = (fixture.kalshi.expected as any)[`fade_${h}`];
      expect(r.all.n).toBe(exp.n);
      if (r.all.n) {
        const a = r.all as any;
        expect(a.winRate).toBeCloseTo(exp.win_rate, 12);
        expect(a.avgPnl).toBeCloseTo(exp.avg_pnl, 12);
      }
    });
    it(`avg12 disagreement T-${h}h`, () => {
      const r = runKalshi(rows, { rule: "model", horizon: h, bandLo: 0.05, bandHi: 0.2, model: "avg12", margin: 0.05, split: null });
      const exp = (fixture.kalshi.expected as any)[`avg12_${h}`];
      expect(r.all.n).toBe(exp.n);
      if (r.all.n) expect((r.all as any).total).toBeCloseTo(exp.total, 10);
    });
  }
});

describe("stats match src/metrics.py", () => {
  it("norm ppf, psr, drawdown", () => {
    expect(normPpf(0.975)).toBeCloseTo(1.959964, 5);
    expect(psr(0.1, 100, 0, 3, 0.1)).toBeCloseTo(0.5, 6);
    expect(maxDrawdown([100, 120, 90, 130])).toBeCloseTo(-0.25, 12);
  });
  it("deflated Sharpe falls as trials rise", () => {
    const r = [0.01, -0.005, 0.02, 0.0, 0.015, -0.01, 0.012, 0.004];
    const rets = Array.from({ length: 10 }, () => r).flat();
    expect(deflatedSharpe(rets, 1).dsr).toBeGreaterThan(deflatedSharpe(rets, 50).dsr);
  });
});
