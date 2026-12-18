import { ArrowLeft, ArrowRight, CircleAlert, Gavel, ListChecks, Target } from "lucide-react";
import { Banner, Card, DataTag, Empty, Metric, PageHead, Status, Table, Verdict, toneOf } from "../components/ui";
import { Evidence, headline } from "../components/Evidence";
import { TimeChart } from "../components/TimeChart";
import { REGISTRY, STATUS_LABEL, STATUS_TONE, registryById, type RegEntry, type RegStatus } from "../lib/registry";
import { colorOf } from "../lib/positions";
import { drawdownSeries } from "../lib/stats";
import { date, num, pct, signedPct, signedUsd, usd } from "../lib/format";
import type { AllData, Point } from "../lib/types";

const LANES: { status: RegStatus[]; title: string; text: string }[] = [
  { status: ["active"], title: "Active hypotheses", text: "Passed the backtest gate well enough to paper trade; still not proven." },
  { status: ["collecting"], title: "Collecting evidence", text: "Running forward on paper or waiting for markets to settle before any verdict." },
  { status: ["untested"], title: "Untested ideas", text: "Written down before looking at any data. No results exist." },
  { status: ["retired"], title: "Retired", text: "Tested and rejected. Kept so the trial count stays honest." },
  { status: ["benchmark", "measurement"], title: "Benchmarks and measurements", text: "Yardsticks, not strategies." },
];

export function StrategiesPage({ data, id }: { data: AllData; id?: string }) {
  if (id) {
    const entry = registryById(id);
    return entry ? <StrategyDetail data={data} r={entry} /> : (
      <div className="stack">
        <a href="#/strategies" className="small row tight"><ArrowLeft size={13} /> Strategies</a>
        <Empty boxed title="Not in the registry">No strategy or idea is registered as "{id}".</Empty>
      </div>
    );
  }
  const counts = (s: RegStatus[]) => REGISTRY.filter((r) => s.includes(r.status)).length;
  return (
    <div className="stack">
      <PageHead
        title="Strategy Intelligence"
        lede="The experiment registry: every strategy and idea APEX has, where it stands and why. A status changes only with a written reason; results never get edited to look better."
      />
      <div className="metric-strip">
        <Metric label="Active" value={counts(["active"])} note="paper trading" />
        <Metric label="Collecting evidence" value={counts(["collecting"])} />
        <Metric label="Untested ideas" value={counts(["untested"])} />
        <Metric label="Retired" value={counts(["retired"])} note="rejected by tests" />
        <Metric label="Trials counted" value={data.research.trial_count} note="feeds the deflated Sharpe ratio" />
      </div>
      {LANES.map((lane) => {
        const items = REGISTRY.filter((r) => lane.status.includes(r.status));
        if (!items.length) return null;
        return (
          <section key={lane.title} className="stack-sm">
            <div className="lane-head"><h2>{lane.title}</h2><span className="faint">{items.length} · {lane.text}</span></div>
            <div className="grid cols-3">
              {items.map((r) => <RegCard key={r.id} r={r} data={data} />)}
            </div>
          </section>
        );
      })}
    </div>
  );
}

function RegCard({ r, data }: { r: RegEntry; data: AllData }) {
  const paper = r.paperId ? data.paper.strategies.find((s) => s.id === r.paperId) : undefined;
  const exp = r.experiments.map((id) => data.research.experiments.find((e) => e.id === id)).find(Boolean);
  return (
    <a href={`#/strategies/${r.id}`} className="reg-card">
      <div className="rc-meta"><Status status={STATUS_TONE[r.status]} label={STATUS_LABEL[r.status]} /><span className="tag">{r.market}</span></div>
      <div className="rc-title">{r.name}</div>
      <div className="rc-text">{r.hypothesis}</div>
      <div className="rc-foot">
        {exp ? <Verdict v={exp.verdict} /> : <span className="faint">no test yet</span>}
        {paper && <span className={`small mono ${toneOf(paper.metrics.total_return) ?? ""}`}>paper {signedPct(paper.metrics.total_return, 2)}</span>}
      </div>
    </a>
  );
}

function dd(curve: Point[]): Point[] {
  const d = drawdownSeries(curve.map(([, v]) => v));
  return curve.map(([t], i) => [t, d[i]]);
}

function StrategyDetail({ data, r }: { data: AllData; r: RegEntry }) {
  const paper = r.paperId ? data.paper.strategies.find((s) => s.id === r.paperId) : undefined;
  const spy = data.paper.strategies.find((s) => s.id === "etf_spy_hold_v1");
  const exps = r.experiments.map((id) => data.research.experiments.find((e) => e.id === id)).filter((e): e is NonNullable<typeof e> => !!e);
  const bt = exps.find((e) => e.kind === "backtest");
  const btCurve = bt?.curves?.["trend 12m"];
  const btSpy = bt?.curves?.["SPY only"];
  const m = paper?.metrics;
  return (
    <div className="stack">
      <a href="#/strategies" className="small row tight"><ArrowLeft size={13} /> Strategy Intelligence</a>
      <PageHead
        eyebrow={<><Status status={STATUS_TONE[r.status]} label={STATUS_LABEL[r.status]} /><span className="tag">{r.market}</span><span className="faint">{r.version}</span></>}
        title={r.name}
        lede={r.hypothesis}
      />
      {r.status === "untested" && <Banner tone="info"><b>No results.</b> This idea has not been tested, so there is nothing to show yet. The plan below was written before looking at any data.</Banner>}

      {paper && m && (
        <div className="metric-strip">
          <Metric label={<><DataTag kind="forward" text="Paper" /> equity</>} value={usd(m.equity)} note={`since ${date(paper.trades[0]?.decided_at ?? r.since)}`} />
          <Metric label="Forward return" value={signedPct(m.total_return, 2)} tone={toneOf(m.total_return)} note={spy && paper.id !== spy.id ? `SPY ${signedPct(spy.metrics.total_return, 2)}` : undefined} />
          <Metric label="Forward max drawdown" value={pct(m.max_drawdown, 2)} tone={m.max_drawdown < 0 ? "neg" : null} />
          <Metric label="Forward Sharpe" value={m.sharpe === null ? "n/a" : num(m.sharpe)} note={m.sharpe_note ?? `${m.observations} observations`} />
          <Metric label="Trades" value={`${m.open_trades} open · ${m.closed_trades} closed`} note={m.win_rate === null ? "no closed trades yet" : `win rate ${pct(m.win_rate, 0)}`} />
          <Metric label="Realized P&L" value={signedUsd(m.realized_pnl)} tone={toneOf(m.realized_pnl)} />
        </div>
      )}

      <div className="grid cols-main-side">
        <div className="stack">
          {(btCurve || paper) && (
            <Card title="Backtest vs forward" sub="kept separate: the backtest used development data, the forward test uses data that arrived after the rules were frozen">
              <div className="grid cols-2">
                <div>
                  <div className="row between" style={{ marginBottom: 6 }}><b className="small">Backtest, growth of $1</b><DataTag kind="backtest" /></div>
                  {btCurve ? (
                    <TimeChart log height={220} format={(v) => `$${v.toFixed(2)}`} lines={[
                      { name: "this strategy", points: btCurve, color: paper ? colorOf(paper.id) : "--series-3" },
                      ...(btSpy ? [{ name: "SPY", points: btSpy, color: "--bench", dashed: true }] : []),
                    ]} />
                  ) : <Empty>No price backtest for this strategy; its development-data test is a per-trade result, shown under Evidence.</Empty>}
                </div>
                <div>
                  <div className="row between" style={{ marginBottom: 6 }}><b className="small">Forward paper equity</b><DataTag kind="forward" /></div>
                  {paper ? (
                    <TimeChart height={220} format={(v) => usd(v, 0)} baseline={{ value: data.paper.start_equity }} lines={[
                      { name: paper.name, points: paper.equity_curve, color: colorOf(paper.id), markers: paper.equity_curve.length < 8 },
                      ...(spy && spy.id !== paper.id ? [{ name: "SPY", points: spy.equity_curve, color: "--bench", dashed: true, markers: spy.equity_curve.length < 8 }] : []),
                    ]} emptyText="No forward marks yet." />
                  ) : <Empty>Not paper traded.</Empty>}
                </div>
              </div>
              {paper && paper.equity_curve.length < 30 && (
                <p className="faint" style={{ margin: "10px 0 0" }}>Only {paper.equity_curve.length} forward observation(s). Forward results mean little until months of data accumulate; nothing is back-filled to make the chart look fuller.</p>
              )}
            </Card>
          )}
          {btCurve && (
            <Card title="Backtest drawdowns" right={<DataTag kind="backtest" />}>
              <TimeChart height={180} format={(v) => pct(v, 1)} lines={[
                { name: "this strategy", points: dd(btCurve), color: paper ? colorOf(paper.id) : "--series-3", area: true },
                ...(btSpy ? [{ name: "SPY", points: dd(btSpy), color: "--bench", area: true }] : []),
              ]} />
            </Card>
          )}
          {exps.map((e) => (
            <Card key={e.id} title={`Evidence: ${e.title}`} sub={headline(e)} right={<Verdict v={e.verdict} />}>
              <Evidence e={e} />
              <div className="row between" style={{ marginTop: 10 }}>
                <span className="faint">{e.holdout}</span>
                <a href={`#/research/${e.id}`} className="small">Experiment details <ArrowRight size={12} /></a>
              </div>
            </Card>
          ))}
          {!exps.length && r.status !== "untested" && <Empty boxed>No recorded experiments for this entry.</Empty>}
        </div>
        <div className="stack">
          <Card title="Decision" icon={<Gavel />}>
            <div className="verdict-box"><Status status={STATUS_TONE[r.status]} label={STATUS_LABEL[r.status]} /><p>{r.decision}</p></div>
            <p className="small" style={{ margin: "10px 0 0" }}><b>Next:</b> {r.next}</p>
            <p className="faint" style={{ margin: "8px 0 0" }}>Status since {date(r.since)}.</p>
          </Card>
          <Card title="Rules" icon={<ListChecks />}>
            <ol className="small" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6 }}>{r.rules.map((x) => <li key={x}>{x}</li>)}</ol>
            <p className="small" style={{ margin: "10px 0 0" }}><b>Costs:</b> {r.costs}</p>
          </Card>
          <Card title="Known weaknesses" icon={<CircleAlert />}>
            <ul className="small" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6 }}>{r.weaknesses.map((x) => <li key={x}>{x}</li>)}</ul>
          </Card>
          {paper && (
            <Card title="Paper strategy" icon={<Target />}>
              <p className="small" style={{ margin: 0 }}>{paper.evidence}</p>
              <a href="#/paper" className="small" style={{ display: "inline-block", marginTop: 8 }}>Positions <ArrowRight size={12} /></a>
            </Card>
          )}
        </div>
      </div>
      {paper && paper.trades.length > 0 && (
        <Card title="Recent paper decisions" flush>
          <Table rows={paper.trades} rowKey={(t) => String(t.trade_id)} onRow={(t) => (window.location.hash = `#/paper/trade/${t.trade_id}`)} initialSort={{ key: "d", desc: true }} pageSize={10} cols={[
            { key: "t", label: "Position", primary: true, render: (t) => <><div className="cell-main mono">{t.ticker}</div><div className="cell-sub">{t.side.toUpperCase()}</div></> },
            { key: "d", label: "Decided", sort: (t) => t.decided_at, render: (t) => date(t.decided_at) },
            { key: "r", label: "Reason", render: (t) => <span className="small">{t.reasoning}</span> },
            { key: "p", label: "P&L", num: true, render: (t) => { const v = t.exit_at ? t.realized_pnl : t.unrealized_pnl; return <span className={toneOf(v) ?? ""}>{signedUsd(v)}</span>; } },
          ]} />
        </Card>
      )}
    </div>
  );
}
