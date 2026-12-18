// Paper positions and portfolio arithmetic, derived from paper.json (and markets.json for the
// Kalshi quotes at decision time). All money here is simulated.

import type { AllData, MarketEvent, Point, Strategy, Trade } from "./types";

/** Each strategy keeps the same color everywhere (color follows the entity, never its rank). */
export const STRATEGY_COLOR: Record<string, string> = {
  kalshi_calibrated_fade_v1: "--series-1",
  cpi_nowcast_disagreement_v1: "--series-2",
  etf_trend_12m_v1: "--series-3",
  etf_spy_hold_v1: "--bench",
};
export const colorOf = (id: string) => STRATEGY_COLOR[id] ?? "--series-7";
export const isBenchmark = (s: Strategy) => s.status === "benchmark";

export type Position = Trade & {
  strategyName: string;
  kind: "kalshi" | "etf";
  status: "open" | "closed";
  cost: number; // what was paid, fee included
  value: number | null; // marked value now (open) or exit proceeds (closed)
  pnl: number | null; // realized (closed) or unrealized (open), fees included
  pnlPct: number | null;
  fees: number;
  heldDays: number;
  slippage: { amount: number | null; note: string };
};

const DAY = 86400000;

function quoteAt(events: MarketEvent[], ticker: string, at: string): { bid: number; ask: number; t: string } | null {
  for (const e of events) {
    const h = e.price_history?.[ticker];
    if (!h) continue;
    let best: { bid: number; ask: number; t: string } | null = null;
    for (const [t, bid, ask] of h) if (t <= at && bid !== null && ask !== null) best = { bid, ask, t };
    return best;
  }
  return null;
}

/** Estimated slippage: what the fill cost beyond the bid/ask midpoint at the time of the decision. */
function slippageOf(t: Trade, kind: "kalshi" | "etf", events: MarketEvent[]): Position["slippage"] {
  if (kind === "etf") return { amount: null, note: "ETF fills use the close; the 10 bp fee is meant to cover spread and commission, so no separate slippage is charged." };
  const q = quoteAt(events, t.ticker, t.decided_at);
  if (!q) return { amount: null, note: "The quote at decision time is not in the exported history, so the spread paid can't be computed here." };
  const mid = t.side === "yes" ? (q.bid + q.ask) / 2 : 1 - (q.bid + q.ask) / 2;
  return { amount: t.quantity * (t.entry_price - mid), note: `Paid ${t.side === "yes" ? "the ask" : "1 − bid"} instead of the midpoint (quote recorded ${q.t.slice(0, 16).replace("T", " ")} UTC).` };
}

export function positions(data: AllData, now = Date.now()): Position[] {
  const events = data.markets.series.flatMap((s) => s.events);
  return data.paper.strategies.flatMap((s) =>
    s.trades.map((t) => {
      const closed = !!t.exit_at;
      const fees = t.entry_fee + (t.exit_fee ?? 0);
      const cost = t.quantity * t.entry_price + t.entry_fee;
      const value = closed ? (t.exit_price ?? 0) * t.quantity : t.mark !== null && t.mark !== undefined ? t.mark * t.quantity : null;
      const pnl = closed ? (t.realized_pnl ?? null) : (t.unrealized_pnl ?? null);
      const end = closed ? new Date(t.exit_at!).getTime() : now;
      return {
        ...t, strategyName: s.name, kind: s.kind, status: closed ? "closed" : "open", cost, value, pnl,
        pnlPct: pnl !== null && cost ? pnl / cost : null, fees, heldDays: Math.max(0, (end - new Date(t.decided_at).getTime()) / DAY),
        slippage: slippageOf(t, s.kind, events),
      } as Position;
    }),
  );
}

/** Add up several equity curves day by day, carrying each one's last value forward. */
export function combine(curves: Point[][], start: number[]): Point[] {
  const days = [...new Set(curves.flatMap((c) => c.map(([t]) => t.slice(0, 10))))].sort();
  const idx = curves.map(() => 0);
  const last = [...start];
  return days.map((d) => {
    curves.forEach((c, i) => {
      while (idx[i] < c.length && c[idx[i]][0].slice(0, 10) <= d) last[i] = c[idx[i]++][1];
    });
    return [d, last.reduce((a, b) => a + b, 0)] as Point;
  });
}

export function activeStrategies(all: Strategy[]) {
  return all.filter((s) => !isBenchmark(s));
}

/** The simulated book across every non-benchmark strategy. */
export function book(data: AllData, now = Date.now()) {
  const strategies = activeStrategies(data.paper.strategies);
  const start = data.paper.start_equity * strategies.length;
  const pos = positions(data, now).filter((p) => strategies.some((s) => s.id === p.strategy));
  const open = pos.filter((p) => p.status === "open");
  const closed = pos.filter((p) => p.status === "closed");
  const sum = (f: (s: Strategy) => number) => strategies.reduce((a, s) => a + f(s), 0);
  const equity = sum((s) => s.metrics.equity);
  const marketValue = open.reduce((a, p) => a + (p.value ?? p.cost), 0);
  const realized = sum((s) => s.metrics.realized_pnl);
  const unrealized = open.reduce((a, p) => a + (p.pnl ?? 0), 0);
  const curve = combine(strategies.map((s) => s.equity_curve), strategies.map(() => data.paper.start_equity));
  const wins = closed.filter((p) => (p.pnl ?? 0) > 0).length;
  const perStrategy = strategies.map((s) => {
    const mv = open.filter((p) => p.strategy === s.id).reduce((a, p) => a + (p.value ?? p.cost), 0);
    return { s, marketValue: mv, cash: s.metrics.equity - mv };
  });
  return {
    strategies, start, equity, marketValue, cash: equity - marketValue, realized, unrealized, open, closed, curve, perStrategy,
    pnl: { day: sum((s) => s.metrics.pnl.day), week: sum((s) => s.metrics.pnl.week), month: sum((s) => s.metrics.pnl.month), all: equity - start },
    totalReturn: equity / start - 1,
    winRate: closed.length ? wins / closed.length : null,
    fees: pos.reduce((a, p) => a + p.fees, 0),
    exposure: equity ? marketValue / equity : 0,
  };
}

/** Index a curve to 100 at its first point, so strategies of different size compare fairly. */
export function indexed(curve: Point[]): Point[] {
  if (!curve.length) return [];
  const base = curve[0][1];
  return curve.map(([t, v]) => [t, (v / base) * 100]);
}

/** Keep the points in the last `days` days of a curve (by the curve's own last date). */
export function windowed(curve: Point[], days: number | null, end: number): Point[] {
  if (days === null || !curve.length) return curve;
  const cutoff = end - days * DAY;
  const inside = curve.filter(([t]) => new Date(t).getTime() >= cutoff);
  // Keep the last point before the window as the starting reference, when there is one.
  const before = curve.filter(([t]) => new Date(t).getTime() < cutoff);
  return before.length ? [before[before.length - 1], ...inside] : inside;
}

export function spanDays(curves: Point[][]): number {
  const ts = curves.flatMap((c) => c.map(([t]) => new Date(t).getTime()));
  return ts.length ? (Math.max(...ts) - Math.min(...ts)) / DAY : 0;
}
