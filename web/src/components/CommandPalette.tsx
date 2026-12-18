import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ArrowRight, CalendarClock, ChartCandlestick, CornerDownLeft, FileText, FlaskConical, Layers, Moon, PanelLeft, RefreshCw, Search, Sun, Wallet } from "lucide-react";
import { ALL_NAV } from "../nav";
import { REGISTRY, STATUS_LABEL } from "../lib/registry";
import { SERIES_INFO } from "../lib/series";
import { eventLabel } from "../lib/format";
import type { AllData } from "../lib/types";

export type Command = { id: string; group: string; label: string; sub?: string; icon: ReactNode; run: () => void; keywords?: string };

const go = (h: string) => () => (window.location.hash = h);

export function buildCommands(data: AllData, actions: { toggleTheme: () => void; toggleSidebar: () => void; reload: () => void; theme: string }): Command[] {
  const cmds: Command[] = [];
  for (const n of ALL_NAV) cmds.push({ id: "nav:" + n.id, group: "Pages", label: n.label, icon: n.icon, run: go(`#/${n.id}`) });
  const sub: [string, string, string][] = [
    ["markets/inflation", "Inflation markets", "cpi core"], ["markets/employment", "Employment markets", "payrolls jobs unemployment"],
    ["markets/fed", "Fed rate markets", "fomc interest"], ["markets/watchlist", "Watchlist", "starred"], ["markets/future", "Stocks & crypto research", "bitcoin equities"],
    ["lab/etf", "Lab: ETF backtest", "trend"], ["lab/kalshi", "Lab: Kalshi rules", "fade"], ["lab/analytics", "Lab: return analytics", "heatmap rolling correlation regime"],
    ["lab/robustness", "Lab: robustness", "sensitivity walk-forward overfitting"], ["lab/forecasts", "Lab: forecast diagnostics", "calibration brier error"],
  ];
  for (const [h, label, kw] of sub) cmds.push({ id: "nav:" + h, group: "Pages", label, icon: <ArrowRight />, run: go(`#/${h}`), keywords: kw });
  for (const r of REGISTRY) cmds.push({ id: "reg:" + r.id, group: "Strategies", label: r.name, sub: STATUS_LABEL[r.status], icon: <Layers />, run: go(`#/strategies/${r.id}`), keywords: r.market });
  for (const e of data.research.experiments) cmds.push({ id: "exp:" + e.id, group: "Experiments", label: e.title, sub: e.verdict, icon: <FlaskConical />, run: go(`#/research/${e.id}`) });
  for (const s of data.markets.series) {
    for (const e of s.events) {
      cmds.push({ id: "ev:" + e.event_ticker, group: "Markets", label: `${SERIES_INFO[s.series]?.short ?? s.series} · ${eventLabel(e.event_ticker)}`, sub: e.event_ticker, icon: <ChartCandlestick />, run: go(`#/markets/event/${e.event_ticker}`), keywords: s.series });
      for (const c of e.ladder) cmds.push({ id: "ct:" + c.ticker, group: "Contracts", label: c.ticker, sub: c.label ?? "", icon: <FileText />, run: go(`#/markets/event/${e.event_ticker}?c=${encodeURIComponent(c.ticker)}`) });
    }
  }
  for (const s of data.paper.strategies)
    for (const t of s.trades) cmds.push({ id: "tr:" + t.trade_id, group: "Paper positions", label: `${t.side.toUpperCase()} ${t.ticker}`, sub: s.name, icon: <Wallet />, run: go(`#/paper/trade/${t.trade_id}`) });
  cmds.push(
    { id: "act:cal", group: "Actions", label: "Next economic releases", icon: <CalendarClock />, run: go("#/markets/calendar") },
    { id: "act:theme", group: "Actions", label: actions.theme === "dark" ? "Switch to light mode" : "Switch to dark mode", icon: actions.theme === "dark" ? <Sun /> : <Moon />, run: actions.toggleTheme, keywords: "theme appearance" },
    { id: "act:side", group: "Actions", label: "Collapse or expand the sidebar", icon: <PanelLeft />, run: actions.toggleSidebar, keywords: "navigation" },
    { id: "act:reload", group: "Actions", label: "Reload data files", icon: <RefreshCw />, run: actions.reload, keywords: "refresh update" },
  );
  return cmds;
}

function score(c: Command, q: string): number {
  if (!q) return c.group === "Pages" || c.group === "Actions" ? 1 : 0;
  const hay = `${c.label} ${c.sub ?? ""} ${c.keywords ?? ""}`.toLowerCase();
  const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.every((t) => hay.includes(t))) return 0;
  const label = c.label.toLowerCase();
  return (label.startsWith(terms[0]) ? 4 : 0) + (label.includes(q.toLowerCase()) ? 2 : 0) + (c.group === "Pages" ? 1.5 : c.group === "Contracts" ? 0 : 1);
}

export function CommandPalette({ open, onClose, commands }: { open: boolean; onClose: () => void; commands: Command[] }) {
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);
  const results = useMemo(() => {
    const scored = commands.map((c) => ({ c, s: score(c, q.trim()) })).filter((x) => x.s > 0);
    scored.sort((a, b) => b.s - a.s);
    const top = scored.slice(0, 40).map((x) => x.c);
    const order = ["Pages", "Strategies", "Markets", "Experiments", "Paper positions", "Contracts", "Actions"];
    return top.sort((a, b) => order.indexOf(a.group) - order.indexOf(b.group));
  }, [commands, q]);

  useEffect(() => {
    if (open) {
      setQ("");
      setSel(0);
    }
  }, [open]);
  useEffect(() => setSel(0), [q]);
  useEffect(() => {
    listRef.current?.querySelector(`[data-i="${sel}"]`)?.scrollIntoView({ block: "nearest" });
  }, [sel]);
  if (!open) return null;

  const run = (c: Command | undefined) => {
    if (!c) return;
    onClose();
    c.run();
  };
  let lastGroup = "";
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <div className="palette" role="dialog" aria-modal="true" aria-label="Command palette">
        <div className="palette-input">
          <Search aria-hidden="true" />
          <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search pages, strategies, markets, contracts, trades…"
            aria-label="Search" aria-controls="palette-list" aria-activedescendant={results[sel] ? `pi-${sel}` : undefined}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(results.length - 1, s + 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
              else if (e.key === "Enter") { e.preventDefault(); run(results[sel]); }
              else if (e.key === "Escape") onClose();
            }} />
          <kbd>esc</kbd>
        </div>
        <div className="palette-list" id="palette-list" role="listbox" ref={listRef}>
          {results.length === 0 && <div className="empty">Nothing matches "{q}".</div>}
          {results.map((c, i) => {
            const head = c.group !== lastGroup ? <div className="palette-group">{c.group}</div> : null;
            lastGroup = c.group;
            return (
              <div key={c.id}>
                {head}
                <div id={`pi-${i}`} data-i={i} role="option" aria-selected={i === sel} className={`palette-item ${i === sel ? "on" : ""}`}
                  onMouseMove={() => setSel(i)} onClick={() => run(c)}>
                  {c.icon}
                  <span className="pi-label">{c.label}</span>
                  {c.sub && <span className="pi-sub">{c.sub}</span>}
                </div>
              </div>
            );
          })}
        </div>
        <div className="palette-foot">
          <span><kbd>↑</kbd> <kbd>↓</kbd> move</span>
          <span><kbd><CornerDownLeft size={10} /></kbd> open</span>
          <span><kbd>Ctrl</kbd> <kbd>K</kbd> toggle</span>
        </div>
      </div>
    </>
  );
}
