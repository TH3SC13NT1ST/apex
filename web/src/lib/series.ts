// What each recorded Kalshi series is, how to format its values, and where it belongs.

import { eventLabel } from "./format";
import type { AllData, MarketEvent, Series } from "./types";

export type Category = "inflation" | "employment" | "fed";
export type SeriesInfo = { label: string; short: string; unit: string; digits: number; scale: number; category: Category; release: string; agency: string; discrete: boolean };

export const SERIES_INFO: Record<string, SeriesInfo> = {
  KXCPI: { label: "CPI, month over month", short: "CPI m/m", unit: "%", digits: 2, scale: 1, category: "inflation", release: "CPI report", agency: "BLS", discrete: true },
  KXCPICORE: { label: "Core CPI, month over month", short: "Core CPI m/m", unit: "%", digits: 2, scale: 1, category: "inflation", release: "CPI report", agency: "BLS", discrete: true },
  KXPAYROLLS: { label: "Nonfarm payrolls change", short: "Payrolls", unit: "k", digits: 0, scale: 0.001, category: "employment", release: "Jobs report", agency: "BLS", discrete: false },
  KXU3: { label: "Unemployment rate (U-3)", short: "Unemployment", unit: "%", digits: 1, scale: 1, category: "employment", release: "Jobs report", agency: "BLS", discrete: true },
  KXFED: { label: "Fed funds target, upper bound", short: "Fed funds", unit: "%", digits: 2, scale: 1, category: "fed", release: "FOMC decision", agency: "Federal Reserve", discrete: true },
  KXFEDDECISION: { label: "Size of the Fed's move", short: "Fed move", unit: "", digits: 0, scale: 1, category: "fed", release: "FOMC decision", agency: "Federal Reserve", discrete: true },
};

export const CATEGORY_LABEL: Record<Category, string> = { inflation: "Inflation", employment: "Employment", fed: "Federal Reserve" };

export function fmtSeries(series: string, v: number | null | undefined, digits?: number): string {
  const f = SERIES_INFO[series];
  if (!f || v === null || v === undefined || !Number.isFinite(v)) return "—";
  const d = digits ?? f.digits;
  return `${(v * f.scale).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d })}${f.unit}`;
}

export const nextEvent = (s: Series | undefined): MarketEvent | undefined =>
  s?.events.find((e) => e.implied?.mean !== null && e.implied?.mean !== undefined) ?? s?.events[0];

/** 'KXCPI-26DEC' -> '2026-12'. */
export function ymOf(ev: string): string {
  const code = ev.split("-")[1] ?? "";
  const mon = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"].indexOf(code.slice(2, 5)) + 1;
  return `20${code.slice(0, 2)}-${String(mon).padStart(2, "0")}`;
}

/* ---------- economic calendar ---------- */

export type CalendarEntry = {
  key: string;
  at: string; // Kalshi close time, which sits just before the scheduled release
  release: string;
  agency: string;
  period: string; // e.g. "Dec 2026 data" or "Jan 2027 meeting"
  category: Category;
  items: { series: string; event: string; previous: number | null; previousAt: string | null; implied: number | null; model: number | null; contracts: number }[];
};

/** Upcoming releases, built only from open Kalshi events (dates) plus settled values (previous)
 *  and the recorded nowcast (the only independent forecast APEX has, for CPI). */
export function calendar(data: AllData, now = Date.now()): CalendarEntry[] {
  const nowcastBy = new Map(data.markets.cpi_model.latest.map((n) => [n.target_month, n]));
  const groups = new Map<string, CalendarEntry>();
  for (const s of data.markets.series) {
    const info = SERIES_INFO[s.series];
    if (!info) continue;
    const prev = s.released.length ? s.released[s.released.length - 1] : null;
    for (const e of s.events) {
      if (new Date(e.close_time).getTime() < now) continue;
      const day = e.close_time.slice(0, 10);
      const key = `${info.release}|${day}`;
      const isFed = info.category === "fed";
      if (!groups.has(key)) {
        groups.set(key, { key, at: e.close_time, release: info.release, agency: info.agency, category: info.category,
          period: `${eventLabel(e.event_ticker)} ${isFed ? "meeting" : "data"}`, items: [] });
      }
      const g = groups.get(key)!;
      if (e.close_time < g.at) g.at = e.close_time;
      const nc = s.series === "KXCPI" ? nowcastBy.get(ymOf(e.event_ticker))?.cpi : s.series === "KXCPICORE" ? nowcastBy.get(ymOf(e.event_ticker))?.core_cpi : null;
      g.items.push({ series: s.series, event: e.event_ticker, previous: prev ? prev[1] : null, previousAt: prev ? prev[0] : null,
        implied: e.implied?.mean ?? null, model: nc ?? null, contracts: e.ladder.length });
    }
  }
  return [...groups.values()].sort((a, b) => a.at.localeCompare(b.at));
}

export function countdown(at: string, now = Date.now()): string {
  const s = Math.max(0, (new Date(at).getTime() - now) / 1000);
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d ${String(h).padStart(2, "0")}h`;
  return `${String(h).padStart(2, "0")}h ${String(m).padStart(2, "0")}m`;
}
