import type { Point, Strategy } from "./types";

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
  return all.filter((s) => s.status !== "benchmark");
}

export function portfolio(all: Strategy[], startEquity: number) {
  const active = activeStrategies(all);
  const curve = combine(active.map((s) => s.equity_curve), active.map(() => startEquity));
  const start = startEquity * active.length;
  const sum = (f: (s: Strategy) => number) => active.reduce((a, s) => a + f(s), 0);
  const closed = sum((s) => s.metrics.closed_trades);
  const wins = active.reduce((a, s) => a + (s.metrics.win_rate ?? 0) * s.metrics.closed_trades, 0);
  return {
    curve, start, equity: sum((s) => s.metrics.equity),
    pnl: { day: sum((s) => s.metrics.pnl.day), week: sum((s) => s.metrics.pnl.week), month: sum((s) => s.metrics.pnl.month), all: sum((s) => s.metrics.pnl.all) },
    closed, open: sum((s) => s.metrics.open_trades), winRate: closed ? wins / closed : null,
  };
}

/** Index a curve to 100 at its first point, so strategies of different size compare fairly. */
export function indexed(curve: Point[]): Point[] {
  if (!curve.length) return [];
  const base = curve[0][1];
  return curve.map(([t, v]) => [t, (v / base) * 100]);
}
