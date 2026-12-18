import { TimeChart } from "../components/TimeChart";
import { Card, Empty, Seg, Table, Tile, toneOf } from "../components/ui";
import { cents, dateTime, num, pct, signedPct, signedUsd, usd } from "../lib/format";
import type { AllData, Strategy, Trade } from "../lib/types";
import { StrategyTable } from "./Overview";
import { useState } from "react";

export function PaperPage({ data, focus }: { data: AllData; focus?: string }) {
  const p = data.paper;
  const sel = p.strategies.find((s) => s.id === focus) ?? p.strategies[0];
  const spy = p.strategies.find((s) => s.id === "etf_spy_hold_v1");
  return (
    <div className="stack">
      <div className="topbar">
        <div>
          <h1>Paper trading</h1>
          <div className="sub">Hypothetical trades on prices recorded live, decided by frozen rules and checked by the risk engine. Forward results only: backtests are kept separate under Research.</div>
        </div>
        <span className="badge"><span className="dot" />simulated · no brokerage connection</span>
      </div>
      <div className="banner info small">
        <div>
          <b>How fills work.</b> Kalshi: buy YES at the recorded ask, NO at 1 − YES bid, plus the taker fee, capped at the size shown on the book; only quotes under 5 minutes old can trade.
          Positions are held to settlement ($1 or $0) and marked at the price you could sell for now. ETFs: first close after each month end, 10 bp of every dollar traded.
          Limits: {pct(p.risk_limits.max_position_risk, 0)} per position, {pct(p.risk_limits.max_event_risk, 0)} per event, {pct(p.risk_limits.daily_loss_stop, 0)} daily and {pct(p.risk_limits.weekly_loss_stop, 0)} weekly loss stops, no averaging down.
        </div>
      </div>
      <Card title="Strategies"><StrategyTable strategies={p.strategies} spy={spy} /></Card>
      <StrategyDetail s={sel} key={sel.id} all={p.strategies} />
    </div>
  );
}

function StrategyDetail({ s, all }: { s: Strategy; all: Strategy[] }) {
  const [view, setView] = useState<"open" | "closed">("open");
  const open = s.trades.filter((t) => !t.exit_at);
  const closed = s.trades.filter((t) => t.exit_at);
  const unreal = open.reduce((a, t) => a + (t.unrealized_pnl ?? 0), 0);
  const m = s.metrics;
  return (
    <Card title={s.name} right={
      <select value={s.id} onChange={(e) => (window.location.hash = `#/paper/${e.target.value}`)} aria-label="Strategy">
        {all.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
      </select>
    }>
      <div className="stack">
        <div className="grid cols-2">
          <div className="stack" style={{ gap: 8 }}>
            <div className="faint">{s.status}</div>
            <p className="small"><b>Hypothesis.</b> {s.hypothesis}</p>
            <p className="small"><b>Evidence so far.</b> {s.evidence}</p>
          </div>
          <div className="grid cols-2" style={{ gap: 10 }}>
            <Tile label="Equity" value={usd(m.equity)} tone={toneOf(m.total_return)} note={signedPct(m.total_return, 2)} />
            <Tile label="Realized / unrealized" value={signedUsd(m.realized_pnl)} note={`unrealized ${signedUsd(unreal)}`} />
            <Tile label="P&L day · week · 30d" value={signedUsd(m.pnl.day)} note={`${signedUsd(m.pnl.week)} · ${signedUsd(m.pnl.month)}`} />
            <Tile label="Capital deployed" value={pct(m.exposure, 1)} note={`max drawdown ${pct(m.max_drawdown, 2)}`} />
          </div>
        </div>
        <TimeChart height={220} format={(v) => usd(v, 0)} lines={[{ name: s.name, points: s.equity_curve, color: "--series-1" }]} emptyText="No equity history yet." />
        <div className="row">
          <Seg value={view} onChange={setView} options={[{ value: "open", label: `Open (${open.length})` }, { value: "closed", label: `Closed (${closed.length})` }]} />
        </div>
        {(view === "open" ? open : closed).length === 0 ? (
          <Empty>
            {view === "open"
              ? s.kind === "kalshi"
                ? "No open positions. This strategy only trades CPI markets that close within 48 hours, so it acts on release mornings."
                : "No open positions."
              : "No closed trades yet."}
          </Empty>
        ) : (
          <Blotter trades={view === "open" ? open : closed} kind={s.kind} closed={view === "closed"} />
        )}
      </div>
    </Card>
  );
}

function Blotter({ trades, kind, closed }: { trades: Trade[]; kind: string; closed: boolean }) {
  const price = (v: number | null | undefined) => (kind === "kalshi" ? cents(v) : usd(v));
  return (
    <Table
      rows={trades}
      rowKey={(t) => String(t.trade_id)}
      initialSort={{ key: "when", desc: true }}
      cols={[
        { key: "when", label: "Decided", render: (t) => <span className="small">{dateTime(t.decided_at)}</span>, sort: (t) => t.decided_at },
        { key: "c", label: "Contract", render: (t) => <><b className="mono">{t.ticker}</b><div className="faint">{t.side.toUpperCase()}</div></> },
        { key: "q", label: kind === "kalshi" ? "Contracts" : "Shares", num: true, render: (t) => num(t.quantity, kind === "kalshi" ? 0 : 3) },
        { key: "e", label: "Entry", num: true, render: (t) => price(t.entry_price) },
        { key: "f", label: "Fee", num: true, render: (t) => usd(t.entry_fee) },
        ...(closed
          ? [
              { key: "x", label: "Exit", num: true, render: (t: Trade) => <>{price(t.exit_price)}<div className="faint">{t.exit_reason}</div></> },
              { key: "xt", label: "Closed", render: (t: Trade) => <span className="small">{dateTime(t.exit_at)}</span> },
              { key: "p", label: "Realized", num: true, render: (t: Trade) => <span className={toneOf(t.realized_pnl) ?? ""}>{signedUsd(t.realized_pnl)}</span>, sort: (t: Trade) => t.realized_pnl ?? 0 },
            ]
          : [
              { key: "m", label: "Mark", num: true, render: (t: Trade) => <>{price(t.mark)}<div className="faint">{t.mark_time ? dateTime(t.mark_time) : ""}</div></> },
              { key: "u", label: "Unrealized", num: true, render: (t: Trade) => <span className={toneOf(t.unrealized_pnl) ?? ""}>{signedUsd(t.unrealized_pnl)}</span>, sort: (t: Trade) => t.unrealized_pnl ?? 0 },
            ]),
        { key: "why", label: "Reasoning", render: (t) => <details><summary className="small">why</summary><div className="reason">{t.reasoning}{t.est_prob !== null && <div className="faint">model probability {pct(t.est_prob, 1)} · logged {dateTime(t.logged_at)}</div>}</div></details> },
      ]}
    />
  );
}
