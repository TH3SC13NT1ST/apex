// Rule-based research summaries. No language model is connected: every sentence below is produced
// by a fixed rule from the exported data, and each answer lists the data it used.

import { REGISTRY } from "./registry";
import { book, positions } from "./positions";
import { calendar, fmtSeries, SERIES_INFO, ymOf } from "./series";
import { ago, date, dateTime, eventLabel, pct, signedPct, signedUsd, usd } from "./format";
import type { AllData } from "./types";

export type BriefTone = "good" | "warn" | "bad" | "info";
export type BriefItem = { kind: "portfolio" | "change" | "signal" | "calendar" | "alert" | "ok"; tone: BriefTone; text: string; href?: string };

const H = 3600000;

/** The day's briefing: what changed, who traded, what's next, what broke. */
export function briefing(data: AllData, now = Date.now()): BriefItem[] {
  const out: BriefItem[] = [];
  const b = book(data, now);
  const spy = data.paper.strategies.find((s) => s.id === "etf_spy_hold_v1");
  out.push({
    kind: "portfolio", tone: "info",
    text: `Simulated book ${usd(b.equity)} (${signedPct(b.totalReturn, 2)} since start), ${signedUsd(b.pnl.day)} over the last day.` +
      (spy ? ` SPY benchmark ${signedPct(spy.metrics.total_return, 2)} over its own period.` : ""),
    href: "#/paper",
  });

  const run = data.system.pipeline_runs[0];
  if (run) {
    const ing = run.steps.ingest?.detail as { snapshots?: number } | undefined;
    const set = run.steps.settle?.detail as { newly_settled?: number } | undefined;
    const pap = run.steps.paper?.detail as { kalshi_trades?: number; etf_orders?: number; settled?: number } | undefined;
    const bits = [
      ing?.snapshots !== undefined ? `${ing.snapshots} quotes ingested` : null,
      set?.newly_settled !== undefined ? `${set.newly_settled} markets newly settled` : null,
      pap ? `${(pap.kalshi_trades ?? 0) + (pap.etf_orders ?? 0)} paper orders, ${pap.settled ?? 0} positions settled` : null,
    ].filter(Boolean);
    out.push({ kind: "change", tone: "info", text: `Last pipeline run ${ago(run.run_at)}: ${bits.join(", ") || "no detail recorded"}.`, href: "#/ops" });
  }
  const changed = data.system.notifications.filter((n) => n.kind === "experiment" && now - new Date(n.created_at).getTime() < 36 * H);
  if (changed.length) out.push({ kind: "change", tone: "info", text: `${changed.length} experiment result${changed.length > 1 ? "s" : ""} recomputed in the last day and a half (code or data changed).`, href: "#/research" });

  const recent = positions(data, now).filter((p) => now - new Date(p.decided_at).getTime() < 36 * H);
  if (recent.length) {
    const by = new Map<string, number>();
    recent.forEach((p) => by.set(p.strategyName, (by.get(p.strategyName) ?? 0) + 1));
    out.push({ kind: "signal", tone: "good", text: `Signals: ${[...by].map(([n, c]) => `${n} opened ${c} position${c > 1 ? "s" : ""}`).join("; ")}.`, href: "#/paper" });
  } else {
    const nextCpi = calendar(data, now).find((c) => c.release === "CPI report");
    out.push({
      kind: "signal", tone: "info",
      text: `No new signals in the last day. The CPI strategies only act within 48 hours of a market's close${nextCpi ? `; the next CPI close is ${date(nextCpi.at)}` : ""}. The ETF strategy rebalances once a month.`,
    });
  }

  const cal = calendar(data, now).slice(0, 3);
  if (cal.length) out.push({ kind: "calendar", tone: "info", text: `Next up: ${cal.map((c) => `${c.release} (${c.period}) ${date(c.at)}`).join(" · ")}.`, href: "#/markets/calendar" });

  const sys = data.system;
  const failed = run ? Object.entries(run.steps).filter(([, s]) => !s.ok).map(([k]) => k) : [];
  const errs = sys.collection_runs[0]?.errors ?? [];
  const stale = sys.hours_since_collection === null || sys.hours_since_collection > 30;
  if (sys.missed_days.length) out.push({ kind: "alert", tone: "bad", text: `Missed collection on ${sys.missed_days.join(", ")}. Those days have no snapshots and can't be recovered from Kalshi later.`, href: "#/ops" });
  if (failed.length) out.push({ kind: "alert", tone: "bad", text: `Pipeline steps failed in the last run: ${failed.join(", ")}.`, href: "#/ops" });
  if (errs.length) out.push({ kind: "alert", tone: "warn", text: `The last collection reported ${errs.length} error${errs.length > 1 ? "s" : ""}: ${errs[0]}`, href: "#/ops" });
  if (stale) out.push({ kind: "alert", tone: "warn", text: `Data is stale: the last successful collection was ${ago(sys.last_successful_collection)}.`, href: "#/ops" });
  if (!sys.missed_days.length && !failed.length && !errs.length && !stale) out.push({ kind: "ok", tone: "good", text: "No system failures: every step of the last run succeeded and no collection day was missed." });
  return out;
}

/* ---------------- research assistant ---------------- */

export type Answer = { id: string; question: string; summary: string; points: string[]; sources: { label: string; href: string }[]; sufficient?: boolean };

export const QUESTIONS: { id: string; question: string; keywords: string[] }[] = [
  { id: "portfolio", question: "What happened to my simulated portfolios?", keywords: ["portfolio", "happen", "pnl", "p&l", "money", "equity", "lose", "lost", "gain", "paper", "today"] },
  { id: "performance", question: "Why did each strategy perform the way it did?", keywords: ["why", "perform", "strategy", "strategies", "well", "poorly", "return", "drawdown"] },
  { id: "disagree", question: "Where do the market and the model disagree?", keywords: ["disagree", "model", "market", "nowcast", "kalshi", "versus", "vs", "gap"] },
  { id: "missing", question: "What data is missing?", keywords: ["missing", "data", "gap", "stale", "fresh", "collect", "missed", "error"] },
  { id: "next", question: "Which hypotheses deserve more research?", keywords: ["next", "hypothes", "research", "idea", "deserve", "explore", "should"] },
  { id: "evidence", question: "Is the evidence statistically sufficient?", keywords: ["evidence", "significant", "statistic", "sufficient", "enough", "confidence", "sample", "sharpe", "luck"] },
];

export function route(text: string): string | null {
  const t = text.toLowerCase();
  let best: string | null = null;
  let bestScore = 0;
  for (const q of QUESTIONS) {
    const score = q.keywords.filter((k) => t.includes(k)).length;
    if (score > bestScore) {
      best = q.id;
      bestScore = score;
    }
  }
  return best;
}

export function answer(id: string, data: AllData, now = Date.now()): Answer {
  const q = QUESTIONS.find((x) => x.id === id)!;
  const b = book(data, now);
  const exps = Object.fromEntries(data.research.experiments.map((e) => [e.id, e]));
  if (id === "portfolio") {
    const pts = data.paper.strategies.map((s) => {
      const m = s.metrics;
      return `${s.name}: ${usd(m.equity)} (${signedPct(m.total_return, 2)}), ${m.open_trades} open and ${m.closed_trades} closed positions, max drawdown ${pct(m.max_drawdown, 2)}.`;
    });
    const fees = b.fees;
    return {
      id, question: q.question,
      summary: `The simulated book is worth ${usd(b.equity)}, ${signedUsd(b.pnl.all)} since it started; ${signedUsd(b.realized)} is realized and ${signedUsd(b.unrealized)} is unrealized. Fees paid so far: ${usd(fees)}.`,
      points: [
        ...pts,
        b.curve.length < 20 ? `Only ${b.curve.length} daily observation${b.curve.length === 1 ? "" : "s"} of forward history exist, so day-to-day moves say almost nothing about skill yet.` : `${b.curve.length} daily observations of forward history.`,
        "All of this is simulated money. No brokerage account is connected and no real order can be placed.",
      ],
      sources: [{ label: "Paper trading", href: "#/paper" }, { label: "paper.json", href: "#/ops" }],
    };
  }
  if (id === "performance") {
    const pts = data.paper.strategies.map((s) => {
      const m = s.metrics;
      const open = s.trades.filter((t) => !t.exit_at);
      const fees = s.trades.reduce((a, t) => a + t.entry_fee + (t.exit_fee ?? 0), 0);
      if (s.kind === "etf") {
        const marks = open.map((t) => `${t.ticker} ${signedUsd(t.unrealized_pnl)}`).join(", ");
        return `${s.name}: ${signedUsd(m.pnl.all)} so far. ${open.length ? `Open holdings marked at the latest close: ${marks}.` : "No open holdings."} ${fees ? `${usd(fees)} of that is trading fees, which every position pays up front.` : ""}`;
      }
      return `${s.name}: ${m.closed_trades + m.open_trades === 0 ? "no positions yet, so its P&L is exactly zero. It trades only CPI brackets within 48 hours of close, on release mornings." : `${signedUsd(m.pnl.all)} from ${m.closed_trades} closed and ${m.open_trades} open positions.`}`;
    });
    const trend = exps.etf_trend_12m;
    return {
      id, question: q.question,
      summary: "Forward results so far mostly reflect entry fees and a day or two of price moves. The backtests explain what each strategy is built to do; the forward record will test it.",
      points: [
        ...pts,
        trend ? `In its backtest, ETF trend following earned ${pct(trend.metrics.table["trend 12m"].CAGR)} a year with a ${pct(trend.metrics.table["trend 12m"].maxDD)} worst drawdown, against SPY's ${pct(trend.metrics.table["SPY only"].CAGR)} and ${pct(trend.metrics.table["SPY only"].maxDD)}: lower return, much smaller losses.` : "",
        "A short forward record can't separate skill from noise; see 'Is the evidence statistically sufficient?'.",
      ].filter(Boolean),
      sources: [{ label: "Strategies", href: "#/strategies" }, { label: "Experiments", href: "#/research" }],
    };
  }
  if (id === "disagree") {
    const pts: string[] = [];
    const cpi = data.markets.series.find((s) => s.series === "KXCPI");
    for (const ev of cpi?.events ?? []) {
      const ym = ymOf(ev.event_ticker);
      const model = data.markets.cpi_model.prob_above[ym];
      const nc = data.markets.cpi_model.latest.find((n) => n.target_month === ym);
      if (!model || !nc || nc.cpi === null) continue;
      const gaps = ev.ladder.filter((r) => r.strike !== null && r.mid !== null && model[r.strike!.toFixed(1)] !== undefined)
        .map((r) => ({ r, m: model[r.strike!.toFixed(1)], d: model[r.strike!.toFixed(1)] - (r.mid as number) }))
        .sort((x, y) => Math.abs(y.d) - Math.abs(x.d));
      pts.push(`${eventLabel(ev.event_ticker)} CPI: the nowcast model centers on ${nc.cpi.toFixed(2)}% m/m; the market-implied mean is ${fmtSeries("KXCPI", ev.implied?.mean)}.`);
      gaps.slice(0, 3).forEach((g) => pts.push(`Above ${g.r.strike}%: model ${pct(g.m, 0)} vs market ${pct(g.r.mid, 0)} (${g.d > 0 ? "model higher" : "market higher"} by ${pct(Math.abs(g.d), 0)}).`));
    }
    return {
      id, question: q.question,
      summary: pts.length
        ? "The only independent model APEX has is the Cleveland Fed nowcast model for headline CPI. Where it disagrees with Kalshi, history says to trust the market: on development months the model's Brier score was worse."
        : "No open CPI event has both a recorded nowcast and market prices right now, so there's nothing to compare. Payrolls, unemployment and Fed markets have no APEX model at all.",
      points: [...pts, "Payrolls, unemployment and the Fed have market prices only. APEX has not built a model for them, so there is no model-vs-market comparison to make."],
      sources: [{ label: "CPI markets", href: "#/markets/inflation" }, { label: "Nowcast experiment", href: "#/research/cpi_nowcast_model" }],
    };
  }
  if (id === "missing") {
    const sys = data.system;
    const pts: string[] = [];
    pts.push(sys.missed_days.length ? `Missed collection days: ${sys.missed_days.join(", ")}. Kalshi doesn't serve past order books, so those snapshots are gone for good.` : "No missed collection days since recording began.");
    const f = sys.freshness ?? {};
    for (const [k, v] of Object.entries(f)) pts.push(`${k.replace(/_/g, " ")}: latest ${v.latest ? dateTime(v.latest) : "never"} (${v.cadence}).`);
    const noModel = Object.entries(SERIES_INFO).filter(([s]) => s !== "KXCPI").map(([, i]) => i.short);
    pts.push(`No independent model exists for ${noModel.join(", ")}: only market prices are recorded for them.`);
    pts.push("KXCPI-25OCT settled at 0.2 although BLS published no October 2025 CPI; it is excluded from baselines until verified.");
    pts.push(`Forward forecast scoring has ${exps.forward_cpi_scoring?.metrics?.n ?? 0} of the ${exps.forward_cpi_scoring?.metrics?.needed_for_G4 ?? 300} resolved forecasts gate G4 needs.`);
    pts.push("Stocks and crypto: no data has been collected yet.");
    return { id, question: q.question, summary: `Collection is ${sys.status === "ok" ? "healthy" : "degraded"}; the last successful run was ${ago(sys.last_successful_collection)}. The gaps that matter are structural (no models outside CPI, little forward history), not broken jobs.`, points: pts, sources: [{ label: "Operations", href: "#/ops" }] };
  }
  if (id === "next") {
    const untested = REGISTRY.filter((r) => r.status === "untested");
    return {
      id, question: q.question,
      summary: `${data.research.trial_count} ideas have been tested and none has shown an edge. Every new test raises the bar for the next (the deflated Sharpe ratio counts trials), so the next candidates should have a reason to work, not just be another variation.`,
      points: [
        "Most promising on data alone: high-count Kalshi series that settle daily. Hundreds of independent outcomes a year give real statistical power, unlike monthly CPI.",
        "The calibrated longshot fade is inconclusive (interval spans zero); forward paper trading costs nothing and adds independent evidence.",
        "ETF trend following works as risk control, not alpha. Testing more lookbacks would mostly add trials; the walk-forward view in the lab shows tuning doesn't help out of sample.",
        ...untested.map((u) => `${u.name}: ${u.decision} ${u.weaknesses[0] ?? ""}`),
        "Keep the CPI holdout locked until a redesigned model has a written hypothesis.",
      ],
      sources: [{ label: "Strategy registry", href: "#/strategies" }, { label: "Robustness lab", href: "#/lab/robustness" }],
    };
  }
  // evidence
  const trend = exps.etf_trend_12m;
  const fade = exps.cpi_rule_fade_longshots;
  const fwd = exps.forward_cpi_scoring;
  const dsr = trend?.metrics?.deflated_sharpe;
  const fadeH = fade?.metrics?.["T-1h"];
  const pts = [
    dsr ? `ETF trend backtest: deflated Sharpe ratio ${pct(dsr.dsr, 0)} after ${dsr.trials} trials. That's the estimated probability its true Sharpe beats the best you'd expect from ${dsr.trials} skill-less tries; the usual bar is 95%, so this is suggestive, not significant.` : "",
    trend ? `ETF trend vs SPY, Sharpe difference 95% interval [${trend.metrics.sharpe_diff_ci["SPY only"][0].toFixed(2)}, ${trend.metrics.sharpe_diff_ci["SPY only"][1].toFixed(2)}]: includes zero.` : "",
    fadeH?.n ? `Longshot fade history: ${fadeH.n} trades, win rate ${pct(fadeH.win_rate, 0)}, average ${(fadeH.avg_pnl * 100).toFixed(1)}¢ per contract, interval ${(fadeH.ci[0] * 100).toFixed(1)}¢ to ${(fadeH.ci[1] * 100).toFixed(1)}¢. A high win rate with an interval spanning zero is not evidence of profit.` : "",
    `Forward forecasts scored: ${fwd?.metrics?.n ?? 0} of ${fwd?.metrics?.needed_for_G4 ?? 300} needed.`,
    `Forward Sharpe ratios need at least 20 daily returns; the longest forward curve has ${Math.max(0, ...data.paper.strategies.map((s) => s.equity_curve.length - 1))}.`,
  ].filter(Boolean);
  return { id, question: q.question, summary: "No. Nothing in APEX currently meets a standard of statistical evidence for profitability, in history or forward. That is the honest state of the research.", points: pts, sources: [{ label: "Experiments", href: "#/research" }, { label: "Strategies", href: "#/strategies" }], sufficient: false };
}
