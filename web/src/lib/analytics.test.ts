import { describe, expect, it } from "vitest";
import { calibrationBins, correlation, correlationMatrix, forecastErrors, monthlyTable, regimes, rolling, sensitivityGrid, trendReturnsByLookback, walkForward } from "./analytics";
import { toCsv } from "./csv";
import { book, combine, positions, windowed } from "./positions";
import { calendar, countdown } from "./series";
import { answer, briefing, route } from "./briefing";
import { rng } from "./stats";
import type { AllData, BacktestInputs, KalshiRow } from "./types";

/* ---------- synthetic data ---------- */

function syntheticEtf(months = 160): BacktestInputs["etf"] {
  const tickers = ["SPY", "EFA", "IEF", "GLD", "SHY"];
  const r = rng(7);
  const dates = Array.from({ length: months }, (_, i) => {
    const y = 2005 + Math.floor(i / 12);
    const m = (i % 12) + 1;
    return `${y}-${String(m).padStart(2, "0")}-28`;
  });
  const prices: Record<string, number[]> = {};
  tickers.forEach((t, k) => {
    let p = 100;
    prices[t] = dates.map((_, i) => (p *= 1 + (t === "SHY" ? 0.001 : 0.004 + 0.04 * (r() - 0.5) + (k === 0 && i % 40 < 8 ? -0.02 : 0))));
  });
  return { dates, cash: "SHY", universe: ["SPY", "EFA", "IEF", "GLD"], labels: {}, prices };
}

const etf = syntheticEtf();

/* ---------- analytics ---------- */

describe("monthly table", () => {
  it("places returns by year and month and compounds the year", () => {
    const t = monthlyTable(["2020-01-31", "2020-02-29", "2021-03-31"], [0.1, -0.1, 0.05]);
    expect(t.years).toEqual(["2020", "2021"]);
    expect(t.cell[0][0]).toBe(0.1);
    expect(t.cell[0][1]).toBe(-0.1);
    expect(t.cell[0][2]).toBeNull();
    expect(t.yearTotal[0]).toBeCloseTo(1.1 * 0.9 - 1, 12);
    expect(t.yearTotal[1]).toBeCloseTo(0.05, 12);
  });
});

describe("rolling statistics", () => {
  it("starts once a full window exists and annualizes volatility", () => {
    const d = Array.from({ length: 30 }, (_, i) => `d${i}`);
    const r = d.map((_, i) => (i % 2 ? 0.02 : -0.01));
    const { sharpe, vol } = rolling(d, r, d.map(() => 0), 12);
    expect(sharpe).toHaveLength(19);
    expect(sharpe[0][0]).toBe("d11");
    expect(vol[0][1]).toBeGreaterThan(0.04);
    expect(vol[0][1]).toBeLessThan(0.06);
  });
});

describe("correlation", () => {
  it("is 1 with itself, -1 with its negative, and symmetric in a matrix", () => {
    const a = [1, 2, 3, 5, 8];
    expect(correlation(a, a)).toBeCloseTo(1, 12);
    expect(correlation(a, a.map((x) => -x))).toBeCloseTo(-1, 12);
    const m = correlationMatrix(etf, ["SPY", "EFA", "GLD"], "0000-00", "9999-99");
    expect(m.months).toBe(etf.dates.length - 1);
    for (let i = 0; i < 3; i++) {
      expect(m.m[i][i]).toBeCloseTo(1, 12);
      for (let j = 0; j < 3; j++) expect(m.m[i][j]).toBeCloseTo(m.m[j][i], 12);
    }
  });
});

describe("parameter sensitivity", () => {
  it("compares every cell on the same months and charges more cost for less Sharpe", () => {
    const g = sensitivityGrid(etf, [3, 12], [0, 100], "0000-00", "9999-99");
    expect(g.months).toBe(etf.dates.length - 13);
    expect(g.cells[1][0]).toBeLessThan(g.cells[0][0]);
    expect(g.cells[1][1]).toBeLessThan(g.cells[0][1]);
  });
});

describe("walk-forward", () => {
  it("chooses each lookback from earlier months only and covers the rest without gaps", () => {
    const wf = walkForward(etf, [3, 6, 12], 12, 36, 12, 10);
    expect(wf.steps.length).toBeGreaterThan(5);
    for (let i = 1; i < wf.steps.length; i++) expect(wf.steps[i].from > wf.steps[i - 1].to).toBe(true);
    expect(wf.oos).toHaveLength(wf.dates.length);
    // The first traded month comes after the training window and the longest lookback.
    expect(etf.dates.indexOf(wf.dates[0])).toBe(12 + 1 + 36);
    // Changing returns after a step's test window must not change that step's choice.
    const later = { ...etf, prices: Object.fromEntries(Object.entries(etf.prices).map(([k, v]) => [k, v.map((p, i) => (i > 100 ? p * (1 + i / 50) : p))])) };
    const wf2 = walkForward(later, [3, 6, 12], 12, 36, 12, 10);
    const cut = wf.steps.findIndex((s) => etf.dates.findIndex((d) => d.startsWith(s.to)) >= 100);
    expect(wf2.steps.slice(0, cut).map((s) => s.chosen)).toEqual(wf.steps.slice(0, cut).map((s) => s.chosen));
  });
});

describe("regimes", () => {
  it("labels every month that has a trend return into exactly one regime", () => {
    const { regimes: rs, labels } = regimes(etf, 12, 10);
    const { byL } = trendReturnsByLookback(etf, [12], 10);
    // The first labelled month needs 12 months of SPY volatility known at its start (t >= 14).
    const withReturn = byL[12].filter((x, t) => x !== null && t >= 14).length;
    expect(rs.reduce((a, r) => a + r.months, 0)).toBe(labels.length);
    expect(labels.length).toBe(withReturn);
  });
});

describe("forecast diagnostics", () => {
  const rows = [
    { h: 1, y: 1, mid: 0.9, avg12: 0.5, last: 0.6, nowcast: null },
    { h: 1, y: 0, mid: 0.2, avg12: 0.5, last: 0.1, nowcast: 0.3 },
    { h: 24, y: 1, mid: 0.7, avg12: 0.5, last: 0.5, nowcast: 0.6 },
  ] as unknown as KalshiRow[];
  it("scores only rows where every chosen forecaster exists", () => {
    const fe = forecastErrors(rows, 1, ["mid", "nowcast"]);
    expect(fe.rows).toHaveLength(1);
    expect(fe.out[0].brier).toBeCloseTo(0.04, 12);
    const all = forecastErrors(rows, 1, ["mid", "avg12"]);
    expect(all.out[0].brier).toBeCloseTo((0.01 + 0.04) / 2, 12);
    expect(all.out[1].bias).toBeCloseTo(0, 12);
  });
  it("bins calibration by forecast", () => {
    const b = calibrationBins(rows.filter((r) => r.h === 1), "mid");
    expect(b).toEqual([{ x: 0.2, y: 0, n: 1 }, { x: 0.9, y: 1, n: 1 }]);
  });
});

/* ---------- positions, CSV, calendar, briefing ---------- */

function fixture(): AllData {
  const trade = (o: Record<string, unknown>) => ({
    trade_id: 1, strategy: "etf_trend_12m_v1", ticker: "SPY", event_ticker: null, side: "long", quantity: 10, entry_price: 100, entry_fee: 1,
    decided_at: "2026-12-01T21:00:00Z", logged_at: "2026-12-01T21:00:00Z", est_prob: null, reasoning: "trend on", exit_price: null, exit_fee: null,
    exit_at: null, exit_reason: null, mark: 110, unrealized_pnl: 99, ...o,
  });
  const metrics = (equity: number, realized = 0) => ({ equity, start_equity: 10000, observations: 2, total_return: equity / 10000 - 1, pnl: { day: 5, week: 10, month: equity - 10000, all: equity - 10000 },
    max_drawdown: -0.01, sharpe: null, sharpe_note: "too few", closed_trades: realized ? 1 : 0, open_trades: 1, win_rate: realized ? 1 : null, realized_pnl: realized, exposure: 0.1 });
  return {
    markets: {
      series: [{ series: "KXCPI", description: "", released: [["2026-12-10", -0.1]], events: [
        { event_ticker: "KXCPI-26DEC", close_time: "2027-01-13T13:29:00Z", ladder: [], implied: { mean: 0.2, buckets: [] }, implied_mean_history: [] },
        { event_ticker: "KXCPI-26NOV", close_time: "2026-12-01T13:29:00Z", ladder: [], implied: null, implied_mean_history: [] },
      ] }],
      cpi_model: { latest: [{ target_month: "2026-12", cpi: 0.25, core_cpi: 0.3, as_of_label: "Dec 17", recorded_at: "2026-12-18T00:00:00Z" }], prob_above: {}, sigma: 0.2 },
    },
    paper: {
      generated_at: "2026-12-18T00:00:00Z", start_equity: 10000, risk_limits: { max_position_risk: 0.02, max_event_risk: 0.1, daily_loss_stop: 0.03, weekly_loss_stop: 0.06, max_quote_age_minutes: 5 },
      strategies: [
        { id: "etf_trend_12m_v1", name: "Trend", kind: "etf", status: "active", hypothesis: "", evidence: "", metrics: metrics(10149, 50),
          equity_curve: [["2026-12-01T21:00:00Z", 9999], ["2026-12-02T21:00:00Z", 10149]],
          trades: [trade({}), trade({ trade_id: 2, ticker: "=GLD", exit_price: 105, exit_fee: 1, exit_at: "2026-12-02T21:00:00Z", realized_pnl: 48, mark: null, unrealized_pnl: null })] },
        { id: "etf_spy_hold_v1", name: "SPY", kind: "etf", status: "benchmark", hypothesis: "", evidence: "", metrics: metrics(10100), equity_curve: [["2026-12-01T21:00:00Z", 10100]], trades: [] },
      ],
    },
    research: { generated_at: "", trial_count: 3, runs: [], experiments: [
      { id: "etf_trend_12m", title: "ETF trend", kind: "backtest", verdict: "no evidence of an edge", family: "etf", first_run: "", code: "", method: "", holdout: "", run_at: "", code_version: "",
        metrics: { deflated_sharpe: { dsr: 0.77, trials: 7 }, sharpe_diff_ci: { "SPY only": [-0.5, 0.3] }, table: { "trend 12m": { Sharpe: 0.5, maxDD: -0.1, CAGR: 0.05 }, "SPY only": { Sharpe: 0.6, maxDD: -0.5, CAGR: 0.1 } } } },
    ] },
    backtest: { generated_at: "", etf, kalshi: [], kalshi_holdout_start: "2025-09-01" },
    system: { generated_at: "2026-12-18T00:00:00Z", status: "ok", last_successful_collection: "2026-12-18T00:00:00Z", hours_since_collection: 1, collection_runs: [], pipeline_runs: [], missed_days: [], row_counts: {}, last_etf_price_date: null, notifications: [] },
  } as unknown as AllData;
}

const NOW = new Date("2026-12-18T12:00:00Z").getTime();

describe("positions and the simulated book", () => {
  const data = fixture();
  it("computes cost, value and P&L per position including fees", () => {
    const [open, closed] = positions(data, NOW);
    expect(open.status).toBe("open");
    expect(open.cost).toBe(1001);
    expect(open.value).toBe(1100);
    expect(open.pnl).toBe(99);
    expect(closed.status).toBe("closed");
    expect(closed.fees).toBe(2);
    expect(closed.value).toBe(1050);
    expect(closed.heldDays).toBeCloseTo(1, 6);
  });
  it("leaves the benchmark out of the book", () => {
    const b = book(data, NOW);
    expect(b.strategies.map((s) => s.id)).toEqual(["etf_trend_12m_v1"]);
    expect(b.equity).toBe(10149);
    expect(b.start).toBe(10000);
    expect(b.realized).toBe(50);
    expect(b.unrealized).toBe(99);
    expect(b.cash).toBe(10149 - 1100);
    expect(b.winRate).toBe(1);
  });
  it("combines curves day by day, carrying values forward", () => {
    const c = combine([[["2026-12-01T21:00:00Z", 1], ["2026-12-03T21:00:00Z", 3]], [["2026-12-02T21:00:00Z", 10]]], [0, 5]);
    expect(c).toEqual([["2026-12-01", 6], ["2026-12-02", 11], ["2026-12-03", 13]]);
  });
  it("windows keep one reference point before the window and never invent points", () => {
    const curve: [string, number][] = [["2026-01-01", 1], ["2026-06-01", 2], ["2026-12-01", 3]];
    const w = windowed(curve, 30, new Date("2026-12-01").getTime());
    expect(w).toEqual([["2026-06-01", 2], ["2026-12-01", 3]]);
    expect(windowed(curve, null, 0)).toBe(curve);
  });
});

describe("CSV export", () => {
  it("quotes delimiters and neutralizes formulas", () => {
    const csv = toCsv(["a", "b"], [["x,y", '=HYPERLINK("e")'], [null, -5]]);
    expect(csv).toBe('a,b\r\n"x,y","\'=HYPERLINK(""e"")"\r\n,-5\r\n');
  });
});

describe("economic calendar", () => {
  it("lists only future events, with the previous print and the model for CPI", () => {
    const c = calendar(fixture(), NOW);
    expect(c).toHaveLength(1);
    expect(c[0].items[0]).toMatchObject({ event: "KXCPI-26DEC", previous: -0.1, implied: 0.2, model: 0.25 });
    expect(countdown("2026-12-20T14:30:00Z", NOW)).toBe("2d 02h");
    expect(countdown("2026-12-18T12:05:00Z", NOW)).toBe("00h 05m");
  });
});

describe("rule-based briefing and assistant", () => {
  const data = fixture();
  it("routes questions by keywords and declines unrelated text", () => {
    expect(route("is this statistically significant?")).toBe("evidence");
    expect(route("what's the weather")).toBeNull();
  });
  it("never reports an edge the research doesn't show", () => {
    const a = answer("evidence", data, NOW);
    expect(a.sufficient).toBe(false);
    expect(`${a.summary} ${a.points.join(" ")}`).not.toMatch(/(?<!no )evidence of an edge|beats the market/i);
    const items = briefing(data, NOW);
    expect(items.length).toBeGreaterThan(2);
    expect(items.some((i) => i.kind === "portfolio")).toBe(true);
  });
});
