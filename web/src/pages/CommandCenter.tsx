import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, ArrowRight, CalendarClock, CheckCircle2, Info, Maximize2, Minimize2, Radio, Wallet, Zap } from "lucide-react";
import { Banner, Card, DataTag, Delta, Metric, Seg, Status, Table, Verdict, toneOf } from "../components/ui";
import { AllocationBar } from "../components/Charts";
import { TimeChart, type Line } from "../components/TimeChart";
import { book, colorOf, isBenchmark, spanDays, windowed } from "../lib/positions";
import { briefing, type BriefItem } from "../lib/briefing";
import { calendar, countdown, fmtSeries, nextEvent, SERIES_INFO } from "../lib/series";
import { date, dateTime, num, pct, signedPct, signedUsd, usd } from "../lib/format";
import { maxDrawdown } from "../lib/stats";
import { useNow, useStored } from "../lib/hooks";
import type { AllData, Point, Strategy } from "../lib/types";

const RANGES = [
  { id: "1D", days: 1 }, { id: "1W", days: 7 }, { id: "1M", days: 30 }, { id: "3M", days: 91 }, { id: "6M", days: 182 }, { id: "1Y", days: 365 }, { id: "ALL", days: null },
] as const;
type RangeId = (typeof RANGES)[number]["id"];

export function CommandCenter({ data }: { data: AllData }) {
  const now = useNow(30000);
  const b = useMemo(() => book(data, now), [data, now]);
  const { research } = data;
  const dd = maxDrawdown([b.start, ...b.curve.map(([, v]) => v)]);
  const items = useMemo(() => briefing(data, now), [data, now]);
  const cal = useMemo(() => calendar(data, now), [data, now]);
  const alerts = items.filter((i) => i.kind === "alert");
  const tested = research.experiments.filter((e) => ["forecast", "trading rule", "backtest"].includes(e.kind));
  const withEdge = tested.filter((e) => e.verdict === "evidence of an edge" || e.verdict === "beats the market");

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <div className="eyebrow"><DataTag kind="sim" /><DataTag kind="forward" /><span>{new Date(now).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" })}</span></div>
          <h1>Command Center</h1>
        </div>
      </div>

      {alerts.filter((a) => a.tone === "bad").map((a) => <Banner key={a.text} tone="bad"><b>Needs attention.</b> {a.text} {a.href && <a href={a.href}>Open operations</a>}</Banner>)}

      <div className="grid cols-main-side">
        <div className="stack">
          <PerformanceCard data={data} b={b} />
          <div className="metric-strip">
            <Metric label="Today's P&L" value={signedUsd(b.pnl.day)} tone={toneOf(b.pnl.day)} note={`7d ${signedUsd(b.pnl.week)} · 30d ${signedUsd(b.pnl.month)}`} />
            <Metric label="All-time P&L" value={signedUsd(b.pnl.all)} tone={toneOf(b.pnl.all)} note={signedPct(b.totalReturn, 2)} />
            <Metric label="Realized" value={signedUsd(b.realized)} tone={toneOf(b.realized)} note={`${b.closed.length} closed positions`} />
            <Metric label="Unrealized" value={signedUsd(b.unrealized)} tone={toneOf(b.unrealized)} note={`${b.open.length} open positions`} />
            <Metric label="Available cash" value={usd(b.cash)} note={`${pct(b.cash / b.equity, 1)} of the book`} />
            <Metric label="Exposure" value={pct(b.exposure, 1)} note={`${usd(b.marketValue, 0)} marked value`} />
            <Metric label="Max drawdown" value={pct(dd, 2)} tone={dd < 0 ? "neg" : null} note="peak to trough, forward" />
            <Metric label="Win rate" value={b.winRate === null ? "—" : pct(b.winRate, 0)} note={b.closed.length ? `${b.closed.length} closed` : "no closed positions yet"} title="A high win rate is not evidence of profit on its own." />
          </div>
        </div>
        <div className="stack">
          <Briefing items={items} />
          <Card title="Upcoming releases" icon={<CalendarClock />} right={<a href="#/markets/calendar" className="small">Calendar <ArrowRight size={12} /></a>} flush>
            {cal.slice(0, 4).map((c) => (
              <a key={c.key} href="#/markets/calendar" className="cal-row" style={{ color: "inherit", gridTemplateColumns: "48px minmax(0,1fr) auto" }}>
                <div className="cal-date"><span className="m">{new Date(c.at).toLocaleDateString("en-US", { month: "short" })}</span><span className="d">{new Date(c.at).getDate()}</span></div>
                <div style={{ minWidth: 0 }}>
                  <div className="cell-main ellipsis">{c.release}</div>
                  <div className="cell-sub ellipsis">{c.period} · {c.items.map((i) => `${SERIES_INFO[i.series].short} ${fmtSeries(i.series, i.implied)}`).join(" · ")}</div>
                </div>
                <span className="countdown">{countdown(c.at, now)}</span>
              </a>
            ))}
            {!cal.length && <div className="empty">No upcoming releases with open markets.</div>}
          </Card>
        </div>
      </div>

      <div className="grid cols-3">
        <Card title="Capital allocation" icon={<Wallet />} sub="by strategy, marked">
          <AllocationBar format={(v) => usd(v, 0)} items={[
            ...b.perStrategy.map(({ s, marketValue }) => ({ label: s.name, value: marketValue, color: colorOf(s.id) })),
            { label: "Simulated cash", value: Math.max(0, b.cash), color: "--surface-3" },
          ]} />
        </Card>
        <Card title="Active paper positions" right={<a href="#/paper" className="small">All <ArrowRight size={12} /></a>} flush>
          <Table rows={b.open} rowKey={(p) => String(p.trade_id)} onRow={(p) => (window.location.hash = `#/paper/trade/${p.trade_id}`)} pageSize={6}
            empty="No open positions." initialSort={{ key: "v", desc: true }} cols={[
              { key: "t", label: "Position", primary: true, render: (p) => <><div className="cell-main mono">{p.ticker}</div><div className="cell-sub">{p.side.toUpperCase()} · {p.strategyName}</div></> },
              { key: "v", label: "Value", num: true, render: (p) => usd(p.value), sort: (p) => p.value },
              { key: "u", label: "P&L", num: true, render: (p) => <span className={toneOf(p.pnl) ?? ""}>{signedUsd(p.pnl)}</span>, sort: (p) => p.pnl },
            ]} />
        </Card>
        <Card title="Research scoreboard" right={<a href="#/strategies" className="small">Registry <ArrowRight size={12} /></a>}>
          <div className="grid keep-2 cols-2" style={{ gap: 10, marginBottom: 12 }}>
            <Metric sm label="Ideas tested" value={research.trial_count} note="each counted as a trial" />
            <Metric sm label="With an edge" value={withEdge.length} tone={withEdge.length ? "pos" : null} note="interval clear of zero" />
          </div>
          <div className="stack-sm">
            {tested.map((e) => (
              <a key={e.id} href={`#/research/${e.id}`} className="row between nowrap" style={{ color: "inherit", gap: 8 }}>
                <span className="small ellipsis">{e.title}</span><Verdict v={e.verdict} />
              </a>
            ))}
          </div>
          <div className="faint" style={{ marginTop: 10 }}>CPI holdout: locked and unopened.</div>
        </Card>
      </div>

      <StrategyTable data={data} />
      <MarketPulse data={data} />
    </div>
  );
}

/* ---------------- performance ---------------- */

function PerformanceCard({ data, b }: { data: AllData; b: ReturnType<typeof book> }) {
  const strategies = data.paper.strategies;
  const bench = strategies.find(isBenchmark);
  const [range, setRange] = useStored<RangeId>("apex.cc.range", "ALL");
  const [mode, setMode] = useStored<"usd" | "pct">("apex.cc.mode", "usd");
  const [hidden, setHidden] = useStored<string[]>("apex.cc.hidden", []);
  const [full, setFull] = useState(false);
  useEffect(() => {
    if (!full) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && setFull(false);
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [full]);

  const span = spanDays(strategies.map((s) => s.equity_curve));
  const end = Math.max(...strategies.flatMap((s) => s.equity_curve.map(([t]) => new Date(t).getTime())), 0);
  const days = RANGES.find((r) => r.id === range)!.days;
  const shown = strategies.filter((s) => !isBenchmark(s) && !hidden.includes(s.id));
  const showBench = !!bench && !hidden.includes(bench.id);
  const lines: Line[] = useMemo(() => {
    const out: Line[] = [];
    if (mode === "usd") {
      // $ view: the selected strategies as one book, and SPY scaled to the same starting capital.
      const start = data.paper.start_equity * shown.length;
      if (shown.length) {
        const sum = combineSelected(shown, data.paper.start_equity);
        out.push({ name: shown.length === strategies.length - (bench ? 1 : 0) ? "APEX paper book" : "Selected strategies", points: windowed(sum, days, end), color: "--accent" });
      }
      if (showBench && bench && shown.length) {
        const k = start / data.paper.start_equity;
        out.push({ name: "SPY, same capital", points: windowed(bench.equity_curve.map(([t, v]) => [t, v * k] as Point), days, end), color: "--bench", dashed: true });
      }
    } else {
      for (const s of shown) out.push({ name: s.name, points: pctCurve(windowed(s.equity_curve, days, end), data.paper.start_equity), color: colorOf(s.id) });
      if (showBench && bench) out.push({ name: "SPY benchmark", points: pctCurve(windowed(bench.equity_curve, days, end), data.paper.start_equity), color: "--bench", dashed: true });
    }
    return out;
  }, [mode, shown.map((s) => s.id).join(), showBench, days, end, data]); // eslint-disable-line react-hooks/exhaustive-deps

  const fmt = mode === "usd" ? (v: number) => usd(v, 0) : (v: number) => signedPct(v / 100, 2);
  const toggle = (id: string) => setHidden(hidden.includes(id) ? hidden.filter((x) => x !== id) : [...hidden, id]);
  const obs = Math.max(...strategies.map((s) => s.equity_curve.length));
  const firstDay = strategies.flatMap((s) => s.equity_curve.map(([t]) => t)).sort()[0];

  const tools = (
    <div className="chart-tools">
      <Seg label="Time range" value={range} onChange={setRange} options={RANGES.map((r) => ({
        value: r.id, label: r.id, dim: r.days !== null && r.days > span + 1, title: r.days !== null && r.days > span + 1 ? `Only ${Math.max(1, Math.ceil(span))} day(s) of forward history exist; this shows all of it.` : undefined,
      }))} />
      <Seg label="Units" value={mode} onChange={setMode} options={[{ value: "usd", label: "$" }, { value: "pct", label: "%" }]} />
      <button className="icon-btn" onClick={() => setFull(!full)} aria-label={full ? "Exit full screen" : "Full-screen chart"} title={full ? "Exit full screen (Esc)" : "Full screen"}>
        {full ? <Minimize2 /> : <Maximize2 />}
      </button>
    </div>
  );
  const filters = (
    <div className="row tight">
      {strategies.map((s) => (
        <button key={s.id} className={`toggle-chip ${hidden.includes(s.id) ? "off" : ""}`} onClick={() => toggle(s.id)} aria-pressed={!hidden.includes(s.id)}>
          <i style={isBenchmark(s) ? { background: "repeating-linear-gradient(90deg, var(--bench) 0 4px, transparent 4px 7px)" } : { background: `var(${colorOf(s.id)})` }} />
          {isBenchmark(s) ? "SPY benchmark" : s.name}
        </button>
      ))}
    </div>
  );
  const chart = (h: number | undefined) => (
    <TimeChart fill={!h} height={h} lines={lines} format={fmt} showLegend={false}
      baseline={mode === "pct" ? { value: 0 } : shown.length ? { value: data.paper.start_equity * shown.length } : undefined}
      emptyText="Select at least one strategy to plot." ariaLabel="Forward paper performance" />
  );
  const note = (
    <div className="chart-note">
      <Info />
      <span>
        Forward paper results only, from {date(firstDay)}: {obs} daily observation{obs === 1 ? "" : "s"} so far{span < 30 ? ", so short ranges and long ranges show the same short history" : ""}. Nothing is back-filled. {mode === "usd" ? "The dotted line is SPY scaled to the same starting capital." : "Each line is its own return since it started."}
      </span>
    </div>
  );

  return (
    <section className="card">
      <div className="hero">
        <div>
          <div className="hero-label">Total simulated portfolio value <DataTag kind="sim" /></div>
          <div className="hero-value">{usd(b.equity)}</div>
          <div className="hero-delta">
            <Delta pill value={b.pnl.all} text={`${signedUsd(b.pnl.all)} · ${signedPct(b.totalReturn, 2)}`} />
            <span>all time</span>
            <Delta value={b.pnl.day} text={signedUsd(b.pnl.day)} />
            <span>today</span>
            {bench && <span>· SPY {signedPct(bench.metrics.total_return, 2)}</span>}
          </div>
        </div>
        <div className="stack-sm" style={{ justifyItems: "end" }}>
          {tools}
        </div>
      </div>
      <div className="card-body" style={{ paddingTop: 10 }}>
        <div style={{ marginBottom: 10 }}>{filters}</div>
        {chart(300)}
        {note}
      </div>
      {full && (
        <div className="fullscreen" role="dialog" aria-label="Performance chart, full screen">
          <div className="row between">
            <div><h2>Forward paper performance</h2><div className="faint">{usd(b.equity)} · {signedPct(b.totalReturn, 2)} all time</div></div>
            {tools}
          </div>
          {filters}
          <div style={{ flex: 1, minHeight: 0 }}>{chart(undefined)}</div>
          {note}
        </div>
      )}
    </section>
  );
}

function combineSelected(sel: Strategy[], start: number): Point[] {
  const days = [...new Set(sel.flatMap((s) => s.equity_curve.map(([t]) => t)))].sort();
  return days.map((t) => [t, sel.reduce((a, s) => {
    const before = s.equity_curve.filter(([x]) => x <= t);
    return a + (before.length ? before[before.length - 1][1] : start);
  }, 0)] as Point);
}

function pctCurve(curve: Point[], start: number): Point[] {
  return curve.map(([t, v]) => [t, (v / start - 1) * 100]);
}

/* ---------------- briefing ---------------- */

const BRIEF_ICON = { portfolio: Wallet, change: Radio, signal: Zap, calendar: CalendarClock, alert: AlertTriangle, ok: CheckCircle2 };

function Briefing({ items }: { items: BriefItem[] }) {
  return (
    <Card title="Daily research briefing" sub="rule-based" right={<a href="#/assistant" className="small">Ask <ArrowRight size={12} /></a>}>
      <div className="brief">
        {items.map((it, i) => {
          const Icon = BRIEF_ICON[it.kind];
          const color = it.tone === "bad" ? "var(--neg)" : it.tone === "warn" ? "var(--warn)" : it.tone === "good" ? "var(--pos)" : undefined;
          return (
            <div key={i} className="brief-item">
              <Icon style={{ color }} />
              <div>{it.text} {it.href && <a href={it.href} className="small">Open</a>}</div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}

/* ---------------- strategies ---------------- */

function StrategyTable({ data }: { data: AllData }) {
  const spy = data.paper.strategies.find(isBenchmark);
  return (
    <Card title="Strategy performance" sub="forward paper, each starts with $10,000" right={<a href="#/strategies" className="small">Strategy pages <ArrowRight size={12} /></a>} flush>
      <Table rows={data.paper.strategies} rowKey={(s) => s.id} onRow={(s) => (window.location.hash = `#/strategies/${s.id}`)} cols={[
        { key: "name", label: "Strategy", primary: true, render: (s) => (
          <div className="row nowrap" style={{ gap: 10 }}>
            <i style={{ width: 10, height: 10, borderRadius: 3, background: `var(${colorOf(s.id)})`, flex: "none" }} />
            <div style={{ minWidth: 0 }}><div className="cell-main">{s.name}</div><div className="cell-sub">{s.status}</div></div>
          </div>
        ) },
        { key: "equity", label: "Equity", num: true, render: (s) => usd(s.metrics.equity), sort: (s) => s.metrics.equity },
        { key: "ret", label: "Return", num: true, render: (s) => <span className={toneOf(s.metrics.total_return) ?? ""}>{signedPct(s.metrics.total_return, 2)}</span>, sort: (s) => s.metrics.total_return },
        { key: "vs", label: "vs SPY", num: true, render: (s) => (spy && s.id !== spy.id ? signedPct(s.metrics.total_return - spy.metrics.total_return, 2) : "—") },
        { key: "dd", label: "Max DD", num: true, render: (s) => pct(s.metrics.max_drawdown, 2), sort: (s) => s.metrics.max_drawdown },
        { key: "sharpe", label: "Sharpe", num: true, render: (s) => (s.metrics.sharpe === null ? <span className="faint" title={s.metrics.sharpe_note ?? ""}>n/a</span> : num(s.metrics.sharpe)) },
        { key: "pos", label: "Open / closed", num: true, render: (s) => `${s.metrics.open_trades} / ${s.metrics.closed_trades}` },
        { key: "win", label: "Win rate", num: true, render: (s) => pct(s.metrics.win_rate, 0) },
      ]} />
    </Card>
  );
}

/* ---------------- market pulse ---------------- */

function MarketPulse({ data }: { data: AllData }) {
  const by = Object.fromEntries(data.markets.series.map((s) => [s.series, s]));
  const nc = data.markets.cpi_model.latest[0];
  const tiles = ["KXCPI", "KXPAYROLLS", "KXU3", "KXFED"].map((code) => ({ code, s: by[code], ev: nextEvent(by[code]) }));
  return (
    <Card title="Market pulse" sub={<>next open event per series · <span title="Recorded once a day">daily snapshot</span></>} right={<a href="#/markets" className="small">Market Intelligence <ArrowRight size={12} /></a>}>
      <div className="grid cols-4">
        {tiles.map(({ code, s, ev }) => (
          <a key={code} href={ev ? `#/markets/event/${ev.event_ticker}` : "#/markets"} className="panel" style={{ color: "inherit", display: "grid", gap: 6 }}>
            <div className="row between nowrap"><span className="small muted ellipsis">{SERIES_INFO[code].label}</span><DataTag kind="market" text="Market" /></div>
            <div className="metric-value" style={{ marginTop: 0 }}>{fmtSeries(code, ev?.implied?.mean)}</div>
            <div className="faint">
              {ev ? <>implied for {ev.event_ticker.split("-")[1]} · closes {date(ev.close_time)}</> : "no open market"}
              {s?.released.length ? <> · last {fmtSeries(code, s.released[s.released.length - 1][1])}</> : null}
            </div>
            {code === "KXCPI" && nc?.cpi != null && (
              <div className="row tight small"><DataTag kind="model" text="Nowcast" /><span>{nc.cpi.toFixed(2)}% for {nc.target_month}</span><Status status="bad" label="retired model" /></div>
            )}
          </a>
        ))}
      </div>
      <div className="faint" style={{ marginTop: 10 }}>Market values are probability-weighted means of Kalshi bracket midpoints (spreads ignored). Only CPI has an independent model, and that model is retired; recorded {dateTime(data.system.last_successful_collection)}.</div>
    </Card>
  );
}
