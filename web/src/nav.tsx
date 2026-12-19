import type { ReactNode } from "react";
import {
  Activity, BookOpenCheck, Radio, CalendarClock, ChartCandlestick, Dna, FlaskConical, Layers, LayoutDashboard, SlidersHorizontal, TrendingUp, Wallet,
} from "lucide-react";

export type NavItem = { id: string; label: string; icon: ReactNode; match: (r: string) => boolean; mobile?: string };
export type NavGroup = { group: string; items: NavItem[] };

const starts = (p: string) => (r: string) => r === p || r.startsWith(p + "/");

export const NAV: NavGroup[] = [
  {
    group: "Monitor",
    items: [
      { id: "", label: "Command Center", icon: <LayoutDashboard />, match: (r) => r === "", mobile: "Home" },
      { id: "live", label: "Live monitor", icon: <Radio />, match: starts("live") },
      { id: "paper", label: "Paper Trading", icon: <Wallet />, match: starts("paper"), mobile: "Paper" },
      { id: "assistant", label: "Research Assistant", icon: <BookOpenCheck />, match: starts("assistant") },
    ],
  },
  {
    group: "Markets",
    items: [
      { id: "markets", label: "Market Intelligence", icon: <ChartCandlestick />, match: (r) => starts("markets")(r) && !r.startsWith("markets/calendar") && !r.startsWith("markets/etf"), mobile: "Markets" },
      { id: "markets/calendar", label: "Economic Calendar", icon: <CalendarClock />, match: starts("markets/calendar") },
      { id: "markets/etf", label: "ETF Trend", icon: <TrendingUp />, match: starts("markets/etf") },
    ],
  },
  {
    group: "Research",
    items: [
      { id: "strategies", label: "Strategies", icon: <Layers />, match: starts("strategies"), mobile: "Research" },
      { id: "research", label: "Experiments", icon: <FlaskConical />, match: starts("research") },
      { id: "evolution", label: "Evolution Engine", icon: <Dna />, match: starts("evolution") },
      { id: "lab", label: "Backtest Lab", icon: <SlidersHorizontal />, match: starts("lab") },
    ],
  },
  {
    group: "Operations",
    items: [{ id: "ops", label: "Operations", icon: <Activity />, match: starts("ops") }],
  },
];

export const ALL_NAV = NAV.flatMap((g) => g.items);

/** Old links keep working after the redesign. */
export function normalize(route: string): string {
  const map: Record<string, string> = {
    system: "ops", etf: "markets/etf", future: "markets/future", "markets/cpi": "markets/inflation", "markets/jobs": "markets/employment", "markets/all": "markets",
  };
  return map[route] ?? route;
}
