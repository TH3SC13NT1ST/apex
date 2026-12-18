import { TimeChart } from "../components/TimeChart";
import { Card, Empty, Table, Tile, Verdict, toneOf } from "../components/ui";
import { date, num, pct, signedPct, signedUsd, usd } from "../lib/format";
import { drawdownSeries } from "../lib/stats";
import type { AllData, Point } from "../lib/types";

const NAMES = ["trend 12m", "equal-weight hold", "60/40 SPY/IEF", "SPY only"];
const COLORS = ["--series-1", "--series-2", "--series-3", "--series-7"];

export function EtfPage({ data }: { data: AllData }) {
  const etf = data.backtest.etf;
  const T = etf.dates.length;
  const lastMonth = etf.dates[T - 1];
  const ret12 = (s: string) => etf.prices[s][T - 1] / etf.prices[s][T - 13] - 1;
  const cashRet = ret12(etf.cash);
  const signals = etf.universe.map((s) => ({ s, label: etf.labels[s], r: ret12(s), on: ret12(s) > cashRet }));
  const on = signals.filter((x) => x.on).length;
  const exp = data.research.experiments.find((e) => e.id === "etf_trend_12m");
  const strat = data.paper.strategies.find((s) => s.id === "etf_trend_12m_v1");
  const spy = data.paper.strategies.find((s) => s.id === "etf_spy_hold_v1");
  const open = strat?.trades.filter((t) => !t.exit_at) ?? [];
  const curves = exp?.curves ?? {};
  return (
    <div className="stack">
      <div className="topbar">
        <div>
          <h1>ETF trend following</h1>
          <div className="sub">Hold each of 8 asset-class ETFs only while its 12-month return beats cash (SHY). Rebalanced monthly; 10 bp per dollar traded.</div>
        </div>
        {exp && <Verdict v={exp.verdict} />}
      </div>

      <div className="grid cols-4">
        <Tile label={`Signal as of ${date(lastMonth)}`} value={`${on} of ${etf.universe.length} on`} note={`${pct(1 - on / etf.universe.length, 1)} in SHY (cash)`} />
        <Tile label="Paper portfolio" value={usd(strat?.metrics.equity)} tone={toneOf(strat?.metrics.total_return)} note={`${signedPct(strat?.metrics.total_return, 2)} since ${date(strat?.trades[0]?.decided_at)}`} />
        <Tile label="SPY benchmark (paper)" value={usd(spy?.metrics.equity)} tone={toneOf(spy?.metrics.total_return)} note={signedPct(spy?.metrics.total_return, 2)} />
        <Tile label="Backtest Sharpe vs SPY" value={exp ? `${num(exp.metrics.table["trend 12m"].Sharpe)} vs ${num(exp.metrics.table["SPY only"].Sharpe)}` : "—"}
          note={exp ? `difference CI [${num(exp.metrics.sharpe_diff_ci["SPY only"][0])}, ${num(exp.metrics.sharpe_diff_ci["SPY only"][1])}]: not significant` : ""} />
      </div>

      <div className="grid cols-2">
        <Card title="Current signals" right={<span className="faint">12-month total return to {date(lastMonth)}</span>}>
          <Table
            rows={signals}
            rowKey={(x) => x.s}
            initialSort={{ key: "r", desc: true }}
            cols={[
              { key: "s", label: "ETF", render: (x) => <><b>{x.s}</b> <span className="faint">{x.label}</span></> },
              { key: "r", label: "12m return", num: true, render: (x) => signedPct(x.r), sort: (x) => x.r },
              { key: "vs", label: "vs cash", num: true, render: (x) => signedPct(x.r - cashRet) },
              { key: "on", label: "Signal", render: (x) => (x.on ? <span className="badge good"><span className="dot" />hold 12.5%</span> : <span className="badge"><span className="dot" />to cash</span>) },
            ]}
          />
          <p className="faint" style={{ marginTop: 8 }}>Cash (SHY) returned {signedPct(cashRet)} over the same 12 months.</p>
        </Card>
        <Card title="Paper holdings" right={<a href="#/paper/etf_trend_12m_v1">Trade log</a>}>
          {open.length === 0 ? <Empty>No open positions yet.</Empty> : (
            <Table rows={open} rowKey={(t) => String(t.trade_id)} cols={[
              { key: "t", label: "ETF", render: (t) => <b>{t.ticker}</b> },
              { key: "q", label: "Shares", num: true, render: (t) => num(t.quantity, 2) },
              { key: "e", label: "Entry", num: true, render: (t) => usd(t.entry_price) },
              { key: "m", label: "Mark", num: true, render: (t) => usd(t.mark) },
              { key: "v", label: "Value", num: true, render: (t) => usd((t.mark ?? 0) * t.quantity) },
              { key: "u", label: "Unrealized", num: true, render: (t) => <span className={toneOf(t.unrealized_pnl) ?? ""}>{signedUsd(t.unrealized_pnl)}</span> },
            ]} />
          )}
          <p className="faint" style={{ marginTop: 8 }}>Marks use dividend-adjusted closes, so unrealized P&L includes dividends. Entry fees (10 bp) are already subtracted.</p>
        </Card>
      </div>

      {exp ? (
        <>
          <Card title={`Backtest: growth of $1, ${exp.metrics.period[0]} to ${exp.metrics.period[1]}`} right={<span className="faint">log scale · historical simulation, not forward results</span>}>
            <TimeChart log height={300} format={(v) => `$${v.toFixed(2)}`} lines={NAMES.filter((n) => curves[n]).map((n, i) => ({ name: n, points: curves[n], color: COLORS[i] }))} />
          </Card>
          <Card title="Backtest drawdowns">
            <TimeChart height={220} format={(v) => pct(v, 1)} lines={["trend 12m", "SPY only"].filter((n) => curves[n]).map((n) => ({ name: n, points: dd(curves[n]), color: n === "SPY only" ? "--series-7" : "--series-1", area: true }))} />
          </Card>
          <Card title="Backtest statistics" right={<a href="#/lab">Change the parameters in the lab</a>}>
            <Table rows={NAMES.filter((n) => exp.metrics.table[n])} rowKey={(n) => n} cols={[
              { key: "n", label: "Strategy", render: (n) => <b>{n}</b> },
              { key: "c", label: "CAGR", num: true, render: (n) => pct(exp.metrics.table[n].CAGR) },
              { key: "v", label: "Volatility", num: true, render: (n) => pct(exp.metrics.table[n].vol) },
              { key: "s", label: "Sharpe", num: true, render: (n) => num(exp.metrics.table[n].Sharpe) },
              { key: "d", label: "Max drawdown", num: true, render: (n) => pct(exp.metrics.table[n].maxDD) },
              { key: "w", label: "Worst month", num: true, render: (n) => pct(exp.metrics.table[n].worst_month) },
            ]} />
            <p className="faint" style={{ marginTop: 8 }}>
              Deflated Sharpe ratio after {exp.metrics.deflated_sharpe.trials} research trials: {pct(exp.metrics.deflated_sharpe.dsr, 0)} probability the true Sharpe beats what luck alone would produce.
              Caveat: the ETF list was chosen knowing these funds survived (mild survivorship bias).
            </p>
          </Card>
        </>
      ) : <Empty>The ETF backtest hasn't been run yet.</Empty>}
    </div>
  );
}

function dd(curve: Point[]): Point[] {
  const d = drawdownSeries(curve.map(([, v]) => v));
  return curve.map(([t], i) => [t, d[i]]);
}
