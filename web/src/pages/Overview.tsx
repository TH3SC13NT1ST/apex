import { Card, Freshness, Status, Table, Tile, Verdict, toneOf } from "../components/ui";
import { TimeChart } from "../components/TimeChart";
import { dateTime, eventLabel, num, pct, signedPct, signedUsd, usd } from "../lib/format";
import { maxDrawdown } from "../lib/stats";
import { activeStrategies, portfolio } from "../lib/portfolio";
import type { AllData, Series, Strategy } from "../lib/types";

const COLORS = ["--series-1", "--series-2", "--series-3", "--series-7"];

export function nextEvent(s: Series | undefined) {
  return s?.events.find((e) => e.implied?.mean !== null && e.implied?.mean !== undefined) ?? s?.events[0];
}

export function Overview({ data }: { data: AllData }) {
  const { paper, system, research, markets } = data;
  const p = portfolio(paper.strategies, paper.start_equity);
  const active = activeStrategies(paper.strategies);
  const spy = paper.strategies.find((s) => s.id === "etf_spy_hold_v1");
  const dd = maxDrawdown([p.start, ...p.curve.map(([, v]) => v)]);
  const dailyRets = p.curve.slice(1).map(([, v], i) => v / p.curve[i][1] - 1);
  const kalshiRisk = active.filter((s) => s.kind === "kalshi").reduce((a, s) => a + (s.metrics.exposure ?? 0) * s.metrics.equity, 0);
  const tested = research.experiments.filter((e) => ["forecast", "trading rule", "backtest"].includes(e.kind));
  const withEdge = tested.filter((e) => e.verdict === "evidence of an edge" || e.verdict === "beats the market");
  const series = Object.fromEntries(markets.series.map((s) => [s.series, s]));
  const nowcast = markets.cpi_model.latest[0];
  const fed = nextEvent(series.KXFED);
  const notes = system.notifications.filter((n) => n.level !== "info").slice(0, 5);

  return (
    <div className="stack">
      <div className="topbar">
        <div>
          <h1>Overview</h1>
          <div className="sub">Forward paper trading on prices recorded live, next to the research record. Nothing here is a real position.</div>
        </div>
        <div className="row">
          <Status status={system.status === "ok" ? "good" : "warn"} label={system.status === "ok" ? "All systems normal" : "Needs attention"} />
          <Freshness at={system.last_successful_collection} />
        </div>
      </div>

      {system.missed_days.length > 0 && (
        <div className="banner bad">
          <b>Missed collection:</b> no successful data collection on {system.missed_days.join(", ")}. <a href="#/system">See system health</a>
        </div>
      )}
      {notes.length > 0 && system.missed_days.length === 0 && (
        <div className="banner warn"><b>{notes.length} alert{notes.length > 1 ? "s" : ""}:</b> {notes[0].message} <a href="#/system">Details</a></div>
      )}

      <div className="grid cols-4">
        <Tile label="Paper portfolio value" value={usd(p.equity)} note={`${active.length} strategies × ${usd(paper.start_equity, 0)} simulated`} />
        <Tile label="All-time P&L" value={signedUsd(p.pnl.all)} tone={toneOf(p.pnl.all)} note={signedPct(p.pnl.all / p.start, 2)} />
        <Tile label="Today / this week" value={<>{signedUsd(p.pnl.day)}</>} tone={toneOf(p.pnl.day)} note={`week ${signedUsd(p.pnl.week)} · 30 days ${signedUsd(p.pnl.month)}`} />
        <Tile label="SPY benchmark (same start)" value={spy ? signedPct(spy.metrics.total_return, 2) : "—"} tone={toneOf(spy?.metrics.total_return)} note={spy ? `${usd(spy.metrics.equity)} from ${usd(paper.start_equity, 0)}` : "not started"} />
        <Tile label="Win rate (closed trades)" value={p.winRate === null ? "—" : pct(p.winRate)} note={p.closed ? `${p.closed} closed · ${p.open} open` : `no closed trades yet · ${p.open} open`} />
        <Tile label="Max drawdown" value={pct(dd, 2)} tone={dd < 0 ? "down" : null} note="peak-to-trough, forward paper portfolio" />
        <Tile label="Sharpe ratio" value={dailyRets.length >= 20 ? num(sharpe(dailyRets)) : "—"} note={dailyRets.length >= 20 ? "annualized from daily returns" : `needs 20+ daily returns (have ${dailyRets.length})`} />
        <Tile label="Kalshi risk at stake" value={usd(kalshiRisk)} note={`limits: ${pct(paper.risk_limits.max_position_risk, 0)}/position, ${pct(paper.risk_limits.max_event_risk, 0)}/event`} />
      </div>

      <div className="grid cols-3 hero">
        <Card title="Forward paper equity vs benchmark" className="span-2" right={<span className="faint">each strategy starts at {usd(paper.start_equity, 0)}</span>}>
          <TimeChart
            format={(v) => usd(v, 0)}
            lines={paper.strategies.map((s, i) => ({ name: s.name, points: s.equity_curve, color: s.status === "benchmark" ? "--text-muted" : COLORS[i % 4], dashed: s.status === "benchmark" }))}
            emptyText="Paper trading started on Dec 18, 2026. The curves fill in as each day's prices are recorded."
          />
          <p className="faint" style={{ marginTop: 8 }}>Forward results only. Historical backtests live under <a href="#/research">Research</a> and are never mixed into these numbers.</p>
        </Card>
        <Card title="Research scoreboard" right={<a href="#/research">All experiments</a>}>
          <div className="kv" style={{ marginBottom: 12 }}>
            <dt>Ideas tested</dt><dd>{tested.length}</dd>
            <dt>With evidence of an edge</dt><dd>{withEdge.length}</dd>
            <dt>CPI holdout</dt><dd>locked, unopened</dd>
          </div>
          <div className="stack" style={{ gap: 8 }}>
            {tested.slice(-5).map((e) => (
              <div key={e.id} className="row" style={{ justifyContent: "space-between", gap: 8 }}>
                <a href={`#/research/${e.id}`} className="small" style={{ flex: 1, minWidth: 0 }}>{e.title}</a>
                <Verdict v={e.verdict} />
              </div>
            ))}
          </div>
        </Card>
      </div>

      <Card title="Strategy comparison (forward paper)">
        <StrategyTable strategies={paper.strategies} spy={spy} />
      </Card>

      <div className="grid cols-4">
        <MarketTile title="Next CPI print" href="#/markets/cpi" s={series.KXCPI} unit="%" digits={2}
          extra={nowcast?.cpi != null ? `Cleveland Fed nowcast ${nowcast.cpi.toFixed(2)}% (${nowcast.target_month})` : undefined} />
        <MarketTile title="Next payrolls" href="#/markets/jobs" s={series.KXPAYROLLS} unit="k" digits={0} scale={0.001} />
        <MarketTile title="Next unemployment rate" href="#/markets/jobs" s={series.KXU3} unit="%" digits={2} />
        <div className="tile">
          <div className="tile-label"><a href="#/markets/fed">Next Fed meeting</a></div>
          <div className="tile-value">{fed?.implied?.mean != null ? `${fed.implied.mean.toFixed(2)}%` : "—"}</div>
          <div className="tile-note">{fed ? `market-implied upper bound after ${eventLabel(fed.event_ticker)} meeting` : "no open market"}</div>
        </div>
      </div>

      <Card title="Recent activity" right={<a href="#/system">System health</a>}>
        {system.notifications.length === 0 ? <p className="muted">No notifications yet.</p> : (
          <div className="stack" style={{ gap: 6 }}>
            {system.notifications.slice(0, 8).map((n) => (
              <div key={n.id} className="row small" style={{ gap: 10 }}>
                <Status status={n.level === "error" ? "bad" : n.level === "warning" ? "warn" : "info"} label={n.kind} />
                <span style={{ flex: 1, minWidth: 0 }}>{n.message}</span>
                <span className="faint">{dateTime(n.created_at)}</span>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

function sharpe(r: number[]) {
  const m = r.reduce((a, b) => a + b, 0) / r.length;
  const sd = Math.sqrt(r.reduce((a, v) => a + (v - m) ** 2, 0) / (r.length - 1));
  return sd ? (m / sd) * Math.sqrt(252) : 0;
}

function MarketTile({ title, href, s, unit, digits, scale = 1, extra }: { title: string; href: string; s?: Series; unit: string; digits: number; scale?: number; extra?: string }) {
  const ev = nextEvent(s);
  const mean = ev?.implied?.mean;
  return (
    <div className="tile">
      <div className="tile-label"><a href={href}>{title}</a></div>
      <div className="tile-value">{mean != null ? `${(mean * scale).toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits })}${unit}` : "—"}</div>
      <div className="tile-note">{ev ? `market-implied, ${eventLabel(ev.event_ticker)}` : "no open market"}{extra ? ` · ${extra}` : ""}</div>
    </div>
  );
}

export function StrategyTable({ strategies, spy }: { strategies: Strategy[]; spy?: Strategy }) {
  return (
    <Table
      rows={strategies}
      rowKey={(s) => s.id}
      onRow={(s) => (window.location.hash = `#/paper/${s.id}`)}
      cols={[
        { key: "name", label: "Strategy", render: (s) => <><b>{s.name}</b><div className="faint">{s.status}</div></> },
        { key: "equity", label: "Equity", num: true, render: (s) => usd(s.metrics.equity), sort: (s) => s.metrics.equity },
        { key: "ret", label: "Return", num: true, render: (s) => <span className={toneOf(s.metrics.total_return) ?? ""}>{signedPct(s.metrics.total_return, 2)}</span>, sort: (s) => s.metrics.total_return },
        { key: "vs", label: "vs SPY", num: true, render: (s) => (spy && s.id !== spy.id ? signedPct(s.metrics.total_return - spy.metrics.total_return, 2) : "—") },
        { key: "dd", label: "Max DD", num: true, render: (s) => pct(s.metrics.max_drawdown, 2), sort: (s) => s.metrics.max_drawdown },
        { key: "sharpe", label: "Sharpe", num: true, render: (s) => (s.metrics.sharpe === null ? <span className="faint" title={s.metrics.sharpe_note ?? ""}>n/a</span> : num(s.metrics.sharpe)) },
        { key: "trades", label: "Open / closed", num: true, render: (s) => `${s.metrics.open_trades} / ${s.metrics.closed_trades}` },
        { key: "win", label: "Win rate", num: true, render: (s) => pct(s.metrics.win_rate) },
      ]}
    />
  );
}
