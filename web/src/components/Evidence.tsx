// The measured evidence for one research experiment, shown the same way on strategy pages and in
// the experiment list. Every number comes from research.json (recomputed from raw data).

import { Fragment } from "react";
import { CalibrationPlot, CIBar } from "./Charts";
import { Table, Verdict } from "./ui";
import { num, pct, signedCents } from "../lib/format";
import type { Experiment } from "../lib/types";

export const KIND_LABEL: Record<string, string> = { forecast: "Forecast model", "trading rule": "Trading rule", backtest: "Backtest", descriptive: "Measurement", forward: "Forward test" };

export function headline(e: Experiment): string {
  const m = e.metrics;
  if (e.kind === "forecast") {
    const h = m["T-1h"];
    return `Brier ${num(h.brier_model, 3)} vs Kalshi ${num(h.brier_kalshi, 3)} (1 h before close, ${h.months} months)`;
  }
  if (e.kind === "trading rule") {
    const h = m["T-1h"];
    return h.n ? `${signedCents(h.avg_pnl)} per contract, 95% CI ${signedCents(h.ci[0])} to ${signedCents(h.ci[1])} (${h.n} trades)` : "no trades";
  }
  if (e.kind === "backtest") {
    const t = m.table["trend 12m"];
    return `CAGR ${pct(t.CAGR)}, Sharpe ${num(t.Sharpe)}, max drawdown ${pct(t.maxDD)}`;
  }
  if (e.kind === "descriptive") return `Brier ${num(m["T-1h"].brier, 3)} 1 h before close, ${m["T-1h"].n} markets`;
  return `${m.n} of ${m.needed_for_G4} resolved forecasts scored`;
}

const HORIZONS = ["T-24h", "T-1h"] as const;
const H_LABEL: Record<string, string> = { "T-24h": "24 h before close", "T-1h": "1 h before close" };

export function Evidence({ e, compact }: { e: Experiment; compact?: boolean }) {
  const m = e.metrics;
  if (e.kind === "forecast") {
    return (
      <div className="stack-sm">
        <Table rows={HORIZONS.filter((h) => m[h])} rowKey={(h) => h} cols={[
          { key: "h", label: "Horizon", primary: true, render: (h) => H_LABEL[h] },
          { key: "n", label: "Markets", num: true, render: (h) => `${m[h].n} (${m[h].months} mo)` },
          { key: "a", label: "Model Brier", num: true, render: (h) => num(m[h].brier_model, 4) },
          { key: "b", label: "Kalshi Brier", num: true, render: (h) => num(m[h].brier_kalshi, 4) },
          { key: "c", label: "Model − Kalshi, 95% CI", render: (h) => (
            <div className="ci-row"><CIBar est={m[h].brier_model - m[h].brier_kalshi} lo={m[h].diff_ci[0]} hi={m[h].diff_ci[1]} domain={[-0.05, 0.2]} color="--neg" />
              <span className="mono small">[{num(m[h].diff_ci[0], 3)}, {num(m[h].diff_ci[1], 3)}]</span></div>
          ) },
        ]} />
        {!compact && <p className="faint" style={{ margin: 0 }}>Brier score: mean squared error of the probability (0 is perfect, lower is better). A difference interval entirely above zero means the model is reliably worse than the market price.</p>}
      </div>
    );
  }
  if (e.kind === "trading rule") {
    return (
      <div className="stack-sm">
        <Table rows={HORIZONS.filter((h) => m[h])} rowKey={(h) => h} cols={[
          { key: "h", label: "Horizon", primary: true, render: (h) => H_LABEL[h] },
          { key: "n", label: "Trades", num: true, render: (h) => `${m[h].n} (${m[h].months} mo)` },
          { key: "w", label: "Win rate", num: true, render: (h) => pct(m[h].win_rate, 0) },
          { key: "a", label: "Avg per contract", num: true, render: (h) => signedCents(m[h].avg_pnl) },
          { key: "c", label: "95% CI (month-clustered)", render: (h) => (m[h].ci ? (
            <div className="ci-row"><CIBar est={m[h].avg_pnl} lo={m[h].ci[0]} hi={m[h].ci[1]} domain={[-0.15, 0.1]} color={m[h].ci[1] < 0 ? "--neg" : m[h].ci[0] > 0 ? "--pos" : "--series-1"} />
              <span className="mono small">{signedCents(m[h].ci[0])} to {signedCents(m[h].ci[1])}</span></div>
          ) : "—") },
        ]} />
        <p className="faint" style={{ margin: 0 }}>Profit after the taker fee and the full spread. A high win rate is not evidence of profit: selling longshots wins about 9 times in 10 and still loses when each loss costs most of a dollar.</p>
      </div>
    );
  }
  if (e.kind === "backtest") {
    const t = m.table as Record<string, { CAGR: number; vol: number; Sharpe: number; maxDD: number; worst_month: number }>;
    const d = m.deflated_sharpe;
    return (
      <div className="stack-sm">
        <Table rows={Object.keys(t)} rowKey={(k) => k} cols={[
          { key: "k", label: "Portfolio", primary: true, render: (k) => <b>{k}</b> },
          { key: "c", label: "CAGR", num: true, render: (k) => pct(t[k].CAGR) },
          { key: "v", label: "Volatility", num: true, render: (k) => pct(t[k].vol) },
          { key: "s", label: "Sharpe", num: true, render: (k) => num(t[k].Sharpe) },
          { key: "d", label: "Max drawdown", num: true, render: (k) => <span className="neg">{pct(t[k].maxDD)}</span> },
          { key: "w", label: "Worst month", num: true, render: (k) => pct(t[k].worst_month) },
        ]} />
        <div className="grid cols-2">
          <div className="panel">
            <div className="metric-label">Sharpe difference, trend minus…</div>
            {Object.entries(m.sharpe_diff_ci as Record<string, [number, number]>).map(([k, [lo, hi]]) => (
              <div key={k} className="ci-row" style={{ marginTop: 8 }}>
                <span className="small" style={{ width: 120 }}>{k}</span>
                <CIBar est={(lo + hi) / 2} lo={lo} hi={hi} domain={[-0.8, 0.6]} />
                <span className="mono small">[{num(lo)}, {num(hi)}]</span>
              </div>
            ))}
            <p className="faint" style={{ margin: "8px 0 0" }}>95% block-bootstrap intervals (12-month blocks). All include zero: no significant difference.</p>
          </div>
          <div className="panel">
            <div className="metric-label">Deflated Sharpe ratio</div>
            <div className="metric-value">{pct(d.dsr, 0)}</div>
            <p className="small" style={{ margin: "6px 0 0" }}>
              The estimated probability that the strategy's true Sharpe ratio is above what the best of {d.trials} skill-less trials would show by luck
              (monthly Sharpe {num(d.sr_per_period, 3)} observed vs a luck threshold of {num(d.sr_luck_threshold, 3)}, adjusted for skew {num(d.skew)} and kurtosis {num(d.kurtosis)} over {d.n} months).
            </p>
            <p className="faint" style={{ margin: "6px 0 0" }}>The usual bar is 95%, so {pct(d.dsr, 0)} is <b>not</b> significant. Against zero alone (no multiple-testing adjustment) the probability is {pct(d.psr_vs_zero, 0)}, which is why the deflated number matters.</p>
          </div>
        </div>
        {!compact && <dl className="kv"><dt>Period</dt><dd>{m.period[0]} to {m.period[1]} ({m.months} months)</dd><dt>Costs</dt><dd>{m.cost_bp} bp per dollar traded</dd></dl>}
      </div>
    );
  }
  if (e.kind === "descriptive") {
    return (
      <div className="stack-sm">
        <CalibrationPlot series={HORIZONS.map((h, i) => ({ name: H_LABEL[h], color: i ? "--series-2" : "--series-1", points: m[h].table.map((b: any) => ({ x: b.avg_forecast, y: b.observed, n: b.n })) }))} />
        <p className="faint" style={{ margin: 0 }}>Points near the diagonal mean prices match how often contracts actually settle YES. Brier {num(m["T-1h"].brier, 3)} on {m["T-1h"].n} markets 1 h before close; {num(m["T-24h"].brier, 3)} on {m["T-24h"].n} at 24 h.</p>
      </div>
    );
  }
  return (
    <div className="stack-sm">
      <div className="row between small"><span>{m.n} of {m.needed_for_G4} resolved forecasts</span><span className="faint">{m.months} months</span></div>
      <div className="alloc-bar" aria-label={`${m.n} of ${m.needed_for_G4}`}><i style={{ width: `${Math.max(0.5, (m.n / m.needed_for_G4) * 100)}%`, background: "var(--accent)" }} /></div>
      <p className="faint" style={{ margin: 0 }}>Scoring starts once recorded markets settle. Gate G4 needs {m.needed_for_G4}+ resolved forecasts; at 20 to 40 brackets a month that is mid-2027 at the earliest.</p>
    </div>
  );
}

export function ExperimentMeta({ e, runs }: { e: Experiment; runs: { run_at: string; code_version: string; verdict: string }[] }) {
  return (
    <dl className="kv">
      <dt>Verdict</dt><dd><Verdict v={e.verdict} /></dd>
      <dt>Type</dt><dd>{KIND_LABEL[e.kind] ?? e.kind} · {e.family.toUpperCase()}</dd>
      <dt>Trial number</dt><dd>{e.trial_number ?? "n/a (not a test of an idea)"}</dd>
      <dt>Holdout</dt><dd>{e.holdout}</dd>
      <dt>Code</dt><dd className="mono">{e.code} @ {e.code_version}</dd>
      <dt>Runs</dt><dd>{runs.map((r) => <Fragment key={r.run_at}><span className="mono small">{r.run_at.slice(0, 16).replace("T", " ")}</span> {r.verdict}<br /></Fragment>)}</dd>
    </dl>
  );
}
