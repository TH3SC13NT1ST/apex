import { useMemo, useState } from "react";
import { ArrowRight, Download, ShieldCheck } from "lucide-react";
import { Banner, Card, DataTag, Drawer, Empty, Freshness, Metric, PageHead, Seg, Table, toneOf, type Col } from "../components/ui";
import { AllocationBar } from "../components/Charts";
import { TimeChart } from "../components/TimeChart";
import { book, colorOf, isBenchmark, positions, type Position } from "../lib/positions";
import { registryById } from "../lib/registry";
import { toCsv, download } from "../lib/csv";
import { cents, date, dateTime, duration, num, pct, signedPct, signedUsd, usd } from "../lib/format";
import { useNow } from "../lib/hooks";
import type { AllData } from "../lib/types";

const price = (p: Position, v: number | null | undefined) => (p.kind === "kalshi" ? cents(v) : usd(v));

export function PaperPage({ data, sub, arg }: { data: AllData; sub?: string; arg?: string }) {
  const now = useNow(60000);
  const all = useMemo(() => positions(data, now), [data, now]);
  const b = useMemo(() => book(data, now), [data, now]);
  // Old links (#/paper/<strategy id>) land on the strategy filter.
  const initialStrategy = sub && sub !== "trade" && data.paper.strategies.some((s) => s.id === sub) ? sub : "all";
  const [status, setStatus] = useState<"open" | "closed" | "all">("all");
  const [strategy, setStrategy] = useState<string>(initialStrategy);
  const [side, setSide] = useState<string>("all");
  const tradeId = sub === "trade" ? Number(arg) : null;
  const selected = all.find((p) => p.trade_id === tradeId) ?? null;
  const rl = data.paper.risk_limits;

  const rows = all.filter((p) => (status === "all" || p.status === status) && (strategy === "all" || p.strategy === strategy) && (side === "all" || p.side === side));
  const exportCsv = () => {
    const header = ["trade_id", "strategy", "ticker", "event", "side", "quantity", "entry_price", "entry_fee", "decided_at", "status", "exit_price", "exit_fee", "exit_at", "exit_reason", "mark", "cost", "value", "pnl", "pnl_pct", "fees", "held_days", "est_slippage", "reasoning"];
    const body = rows.map((p) => [p.trade_id, p.strategy, p.ticker, p.event_ticker, p.side, p.quantity, p.entry_price, p.entry_fee, p.decided_at, p.status, p.exit_price, p.exit_fee, p.exit_at, p.exit_reason, p.mark ?? null, round(p.cost), round(p.value), round(p.pnl), p.pnlPct === null ? null : round(p.pnlPct, 6), round(p.fees), round(p.heldDays, 3), round(p.slippage.amount), p.reasoning]);
    download(`apex-paper-trades-${new Date(now).toISOString().slice(0, 10)}.csv`, toCsv(header, body));
  };
  const open = (p: Position) => (window.location.hash = `#/paper/trade/${p.trade_id}`);
  const close = () => (window.location.hash = "#/paper");

  const cols: Col<Position>[] = [
    { key: "pos", label: "Position", primary: true, sort: (p) => p.ticker, render: (p) => (
      <div className="row nowrap" style={{ gap: 10 }}>
        <i style={{ width: 4, height: 28, borderRadius: 2, background: `var(${colorOf(p.strategy)})`, flex: "none" }} aria-hidden="true" />
        <div style={{ minWidth: 0 }}><div className="cell-main mono">{p.ticker}</div><div className="cell-sub">{p.side.toUpperCase()} · {p.strategyName}</div></div>
      </div>
    ) },
    { key: "status", label: "Status", sort: (p) => p.status, render: (p) => <span className={`badge ${p.status === "open" ? "accent" : ""}`}>{p.status}</span> },
    { key: "opened", label: "Opened", sort: (p) => p.decided_at, render: (p) => date(p.decided_at) },
    { key: "qty", label: "Size", num: true, sort: (p) => p.quantity, render: (p) => num(p.quantity, p.kind === "etf" ? 2 : 0) },
    { key: "entry", label: "Entry", num: true, render: (p) => price(p, p.entry_price) },
    { key: "exit", label: "Mark / exit", num: true, render: (p) => price(p, p.status === "closed" ? p.exit_price : p.mark) },
    { key: "value", label: "Value", num: true, sort: (p) => p.value, render: (p) => usd(p.value) },
    { key: "pnl", label: "P&L", num: true, sort: (p) => p.pnl, render: (p) => <span className={toneOf(p.pnl) ?? ""}>{signedUsd(p.pnl)}</span> },
    { key: "pct", label: "Return", num: true, sort: (p) => p.pnlPct, render: (p) => <span className={toneOf(p.pnlPct) ?? ""}>{signedPct(p.pnlPct, 2)}</span> },
    { key: "fees", label: "Fees", num: true, sort: (p) => p.fees, render: (p) => usd(p.fees) },
    { key: "held", label: "Held", num: true, sort: (p) => p.heldDays, render: (p) => duration(p.heldDays) },
  ];

  return (
    <div className="stack">
      <PageHead
        eyebrow={<><DataTag kind="sim" /><DataTag kind="forward" /></>}
        title="Paper Trading Center"
        lede="Every simulated position the strategies have taken, priced from recorded quotes. All money here is pretend: APEX has no brokerage or exchange account and cannot place real orders."
        actions={<Freshness at={data.paper.generated_at} label="Marked" />}
      />
      <div className="metric-strip">
        <Metric label="Simulated equity" value={usd(b.equity)} note={`started ${usd(b.start, 0)}`} />
        <Metric label="Total P&L" value={signedUsd(b.pnl.all)} tone={toneOf(b.pnl.all)} note={signedPct(b.totalReturn, 2)} />
        <Metric label="Realized" value={signedUsd(b.realized)} tone={toneOf(b.realized)} note={`${b.closed.length} closed`} />
        <Metric label="Unrealized" value={signedUsd(b.unrealized)} tone={toneOf(b.unrealized)} note={`${b.open.length} open`} />
        <Metric label="Fees paid" value={usd(b.fees)} note="included in P&L" />
        <Metric label="Cash" value={usd(b.cash)} note={`${pct(b.exposure, 1)} invested`} />
      </div>
      <div className="grid cols-main-side">
        <Card title="Equity by strategy" sub="forward paper, $10,000 each">
          <TimeChart height={240} format={(v) => usd(v, 0)} baseline={{ value: data.paper.start_equity }}
            lines={data.paper.strategies.map((s) => ({ name: isBenchmark(s) ? "SPY benchmark" : s.name, points: s.equity_curve, color: colorOf(s.id), dashed: isBenchmark(s), markers: s.equity_curve.length < 8 }))}
            emptyText="No marks recorded yet." />
          <p className="faint" style={{ margin: "8px 0 0" }}>{Math.max(...data.paper.strategies.map((s) => s.equity_curve.length))} observation(s) so far; each curve grows by one point per daily run.</p>
        </Card>
        <div className="stack">
          <Card title="Allocation" sub="marked value by position">
            <AllocationBar format={(v) => usd(v, 0)} items={[
              ...b.open.map((p, i) => ({ label: `${p.ticker}${p.side === "no" ? " NO" : ""}`, value: p.value ?? p.cost, color: `--series-${(i % 6) + 1}`, note: p.strategyName })),
              { label: "Cash", value: Math.max(0, b.cash), color: "--surface-3" },
            ]} />
          </Card>
          <Card title="Risk limits" icon={<ShieldCheck />}>
            <dl className="kv">
              <dt>Per position</dt><dd>{pct(rl.max_position_risk, 0)} of equity at risk</dd>
              <dt>Per event</dt><dd>{pct(rl.max_event_risk, 0)}</dd>
              <dt>Loss stops</dt><dd>{pct(rl.daily_loss_stop, 0)} daily · {pct(rl.weekly_loss_stop, 0)} weekly</dd>
              <dt>Quote age</dt><dd>at most {rl.max_quote_age_minutes} min old</dd>
            </dl>
          </Card>
        </div>
      </div>
      <Card title="Positions and trade history" flush right={<button className="btn sm" onClick={exportCsv} disabled={!rows.length}><Download />Export CSV</button>}>
        <Table rows={rows} cols={cols} rowKey={(p) => String(p.trade_id)} onRow={open} selected={selected ? String(selected.trade_id) : null}
          initialSort={{ key: "opened", desc: true }} search={(p) => `${p.ticker} ${p.event_ticker ?? ""} ${p.strategyName} ${p.reasoning} ${p.side}`}
          empty={all.length ? "No positions match these filters." : "No paper trades yet."}
          tools={<>
            <Seg label="Status" value={status} onChange={setStatus} options={[{ value: "all", label: "All" }, { value: "open", label: `Open ${b.open.length}` }, { value: "closed", label: `Closed ${b.closed.length}` }]} />
            <select value={strategy} onChange={(e) => setStrategy(e.target.value)} aria-label="Strategy">
              <option value="all">All strategies</option>
              {data.paper.strategies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
            <select value={side} onChange={(e) => setSide(e.target.value)} aria-label="Side">
              <option value="all">Any side</option>
              {[...new Set(all.map((p) => p.side))].map((s) => <option key={s} value={s}>{s.toUpperCase()}</option>)}
            </select>
          </>} />
      </Card>
      <Card title="Per strategy" flush>
        <Table rows={data.paper.strategies} rowKey={(s) => s.id} onRow={(s) => (window.location.hash = `#/strategies/${registryById(s.id)?.id ?? ""}`)} cols={[
          { key: "n", label: "Strategy", primary: true, render: (s) => <><div className="cell-main">{s.name}</div><div className="cell-sub">{s.status}</div></> },
          { key: "eq", label: "Equity", num: true, render: (s) => usd(s.metrics.equity) },
          { key: "r", label: "Return", num: true, render: (s) => <span className={toneOf(s.metrics.total_return) ?? ""}>{signedPct(s.metrics.total_return, 2)}</span> },
          { key: "rp", label: "Realized", num: true, render: (s) => signedUsd(s.metrics.realized_pnl) },
          { key: "ex", label: "Exposure", num: true, render: (s) => pct(s.metrics.exposure, 0) },
          { key: "t", label: "Open / closed", num: true, render: (s) => `${s.metrics.open_trades} / ${s.metrics.closed_trades}` },
          { key: "w", label: "Win rate", num: true, render: (s) => pct(s.metrics.win_rate, 0) },
        ]} />
        <div className="card-foot">A high win rate is not evidence of profit: a strategy can win most trades and still lose money on the few it loses.</div>
      </Card>
      <TradeDrawer p={selected} data={data} onClose={close} open={tradeId !== null} />
    </div>
  );
}

function round(v: number | null | undefined, d = 4) {
  return v === null || v === undefined ? null : Math.round(v * 10 ** d) / 10 ** d;
}

function TradeDrawer({ p, data, onClose, open }: { p: Position | null; data: AllData; onClose: () => void; open: boolean }) {
  const reg = p ? registryById(p.strategy) : undefined;
  const ev = p?.event_ticker ? data.markets.series.flatMap((s) => s.events).find((e) => e.event_ticker === p.event_ticker) : undefined;
  const hist = p && ev ? ev.price_history?.[p.ticker] ?? [] : [];
  const mid = hist.map((h) => {
    const m = h[1] !== null && h[2] !== null ? ((h[1] as number) + (h[2] as number)) / 2 : null;
    return [h[0], m === null ? null : p!.side === "no" ? 1 - m : m] as [string, number | null];
  });
  return (
    <Drawer open={open} onClose={onClose} title={p ? `${p.side.toUpperCase()} ${p.ticker}` : "Trade"} sub={p ? <>{p.strategyName} · trade #{p.trade_id}</> : null}
      actions={p?.event_ticker && ev ? <a className="btn sm" href={`#/markets/event/${p.event_ticker}?c=${encodeURIComponent(p.ticker)}`}>Market <ArrowRight /></a> : undefined}>
      {p ? (
        <>
          <Banner tone="info">Simulated position. No order was sent anywhere.</Banner>
          <div className="grid keep-2 cols-2">
            <Metric sm label={p.status === "open" ? "Unrealized P&L" : "Realized P&L"} value={signedUsd(p.pnl)} tone={toneOf(p.pnl)} note={signedPct(p.pnlPct, 2)} />
            <Metric sm label={p.status === "open" ? "Marked value" : "Exit proceeds"} value={usd(p.value)} note={`cost ${usd(p.cost)} incl. fee`} />
            <Metric sm label="Size" value={num(p.quantity, p.kind === "etf" ? 4 : 0)} note={p.kind === "etf" ? "shares" : "contracts"} />
            <Metric sm label="Held" value={duration(p.heldDays)} note={p.status === "open" ? "still open" : `closed ${date(p.exit_at)}`} />
          </div>
          <div>
            <h3>Timeline</h3>
            <div className="timeline">
              <div className="tl-item">
                <div className="tl-time">{dateTime(p.decided_at)}</div>
                <div><b>Decision.</b> {p.side.toUpperCase()} {num(p.quantity, p.kind === "etf" ? 4 : 0)} at {price(p, p.entry_price)}{p.est_prob !== null ? `, estimated probability ${pct(p.est_prob, 0)}` : ""}. Fee {usd(p.entry_fee)}.</div>
              </div>
              <div className="tl-item">
                <div className="tl-time">{dateTime(p.logged_at)}</div>
                <div><b>Logged</b> to the append-only paper ledger.</div>
              </div>
              {p.status === "open" && p.mark_time && (
                <div className="tl-item">
                  <div className="tl-time">{dateTime(p.mark_time)}</div>
                  <div><b>Latest mark.</b> {price(p, p.mark)}, value {usd(p.value)}.</div>
                </div>
              )}
              {p.status === "closed" && (
                <div className="tl-item">
                  <div className="tl-time">{dateTime(p.exit_at)}</div>
                  <div><b>Closed</b> at {price(p, p.exit_price)}{p.exit_reason ? ` (${p.exit_reason})` : ""}. Fee {usd(p.exit_fee)}.</div>
                </div>
              )}
            </div>
          </div>
          <div>
            <h3>Why it was taken</h3>
            <div className="reason">{p.reasoning || "No reason recorded."}</div>
            {reg && <p className="faint" style={{ marginTop: 8 }}>Rule: {reg.rules} <a href={`#/strategies/${reg.id}`}>Strategy page</a></p>}
          </div>
          {p.kind === "kalshi" && (
            <div>
              <h3>Contract price since entry</h3>
              <TimeChart height={180} format={(v) => cents(v)} baseline={{ value: p.entry_price, label: "entry" }}
                lines={[{ name: `${p.side.toUpperCase()} midpoint`, points: mid, color: colorOf(p.strategy), markers: true }]} emptyText="No recorded quotes for this contract in the export." />
            </div>
          )}
          <dl className="kv">
            <dt>Entry</dt><dd>{price(p, p.entry_price)}</dd>
            <dt>Mark / exit</dt><dd>{price(p, p.status === "closed" ? p.exit_price : p.mark)}</dd>
            <dt>Fees</dt><dd>{usd(p.fees)}</dd>
            <dt>Est. slippage</dt><dd>{p.slippage.amount === null ? "not estimated" : usd(p.slippage.amount)}<div className="faint">{p.slippage.note}</div></dd>
            <dt>Event</dt><dd className="mono">{p.event_ticker ?? "—"}</dd>
            <dt>Strategy</dt><dd>{p.strategyName}</dd>
          </dl>
        </>
      ) : <Empty>That trade isn't in the ledger.</Empty>}
    </Drawer>
  );
}
