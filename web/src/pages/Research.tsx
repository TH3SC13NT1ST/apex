import { Fragment } from "react";
import { CalibrationPlot } from "../components/Bars";
import { Card, Table, Tile, Verdict } from "../components/ui";
import { date, dateTime, num, pct, signedCents } from "../lib/format";
import type { AllData, Experiment } from "../lib/types";

const KIND_LABEL: Record<string, string> = { forecast: "Forecast model", "trading rule": "Trading rule", backtest: "Backtest", descriptive: "Measurement", forward: "Forward test" };

function headline(e: Experiment): string {
  const m = e.metrics;
  if (e.kind === "forecast") {
    const h = m["T-1h"];
    return `Brier ${num(h.brier_model, 3)} vs Kalshi ${num(h.brier_kalshi, 3)} (T-1h, ${h.months} months)`;
  }
  if (e.kind === "trading rule") {
    const h = m["T-1h"];
    return h.n ? `${signedCents(h.avg_pnl)}/contract, 95% CI ${signedCents(h.ci[0])} to ${signedCents(h.ci[1])} (${h.n} trades)` : "no trades";
  }
  if (e.kind === "backtest") {
    const t = m.table["trend 12m"];
    return `CAGR ${pct(t.CAGR)}, Sharpe ${num(t.Sharpe)}, max DD ${pct(t.maxDD)}`;
  }
  if (e.kind === "descriptive") return `Brier ${num(m["T-1h"].brier, 3)} at T-1h on ${m["T-1h"].n} markets`;
  return `${m.n} of ${m.needed_for_G4} resolved forecasts scored`;
}

export function ResearchPage({ data, focus }: { data: AllData; focus?: string }) {
  const r = data.research;
  const tested = r.experiments.filter((e) => ["forecast", "trading rule", "backtest"].includes(e.kind));
  const edge = tested.filter((e) => e.verdict === "evidence of an edge" || e.verdict === "beats the market").length;
  const sel = r.experiments.find((e) => e.id === focus);
  return (
    <div className="stack">
      <div className="topbar">
        <div>
          <h1>Experiments</h1>
          <div className="sub">Every idea tested so far, recomputed from raw data by the same code that produced the research log. Failures are listed exactly like successes.</div>
        </div>
        <span className="faint">last recomputed {dateTime(r.experiments[0]?.run_at)}</span>
      </div>
      <div className="grid cols-4">
        <Tile label="Ideas tested (trials)" value={r.trial_count} note="each one raises the bar for the next (multiple testing)" />
        <Tile label="With evidence of an edge" value={edge} note="95% interval clear of zero, after fees" />
        <Tile label="Worse than the market" value={tested.filter((e) => e.verdict.startsWith("worse") || e.verdict.startsWith("loses")).length} />
        <Tile label="CPI holdout" value="Locked" note="events closing on/after Sep 1, 2025 stay unopened for a future candidate" />
      </div>
      <Card title="All experiments">
        <Table
          rows={r.experiments}
          rowKey={(e) => e.id}
          onRow={(e) => (window.location.hash = `#/research/${e.id}`)}
          cols={[
            { key: "n", label: "#", num: true, render: (e) => e.trial_number ?? "—", sort: (e) => e.trial_number ?? 99 },
            { key: "t", label: "Experiment", render: (e) => <><b>{e.title}</b><div className="faint">{KIND_LABEL[e.kind] ?? e.kind} · {e.family.toUpperCase()} · first run {date(e.first_run)}</div></> },
            { key: "h", label: "Result", render: (e) => <span className="small">{headline(e)}</span> },
            { key: "v", label: "Verdict", render: (e) => <Verdict v={e.verdict} />, sort: (e) => e.verdict },
            { key: "ho", label: "Holdout", render: (e) => <span className="faint">{e.holdout}</span> },
          ]}
        />
      </Card>
      {sel && <Detail e={sel} runs={r.runs.filter((x) => x.experiment_id === sel.id)} />}
      <Card title="How to read this">
        <ul className="small muted" style={{ margin: 0, paddingLeft: 18 }}>
          <li><b>Brier score</b>: average squared error of a probability forecast. 0 is perfect, 0.25 is a coin flip. Lower is better.</li>
          <li><b>95% interval</b>: computed by resampling whole months, because the brackets in one month all depend on the same print and aren't independent.</li>
          <li><b>"No evidence of an edge"</b> means the interval includes zero. It does not mean the strategy is safe, only that the data can't tell it from luck.</li>
          <li><b>Costs</b>: Kalshi rules pay the quoted ask (or 1 − bid) plus the taker fee; ETF backtests pay 10 bp of every dollar traded.</li>
          <li><b>Overfitting</b>: the trial count feeds the deflated Sharpe ratio, and the CPI holdout is kept unopened so one clean test remains.</li>
        </ul>
      </Card>
    </div>
  );
}

function Detail({ e, runs }: { e: Experiment; runs: { run_at: string; code_version: string; verdict: string }[] }) {
  const m = e.metrics;
  return (
    <Card title={e.title} right={<Verdict v={e.verdict} />}>
      <div className="grid cols-2">
        <div className="stack" style={{ gap: 10 }}>
          <p className="small"><b>Method.</b> {e.method}</p>
          <dl className="kv">
            <dt>Code</dt><dd className="mono">{e.code}</dd>
            <dt>Commit</dt><dd className="mono">{e.code_version}</dd>
            <dt>Holdout</dt><dd>{e.holdout}</dd>
            <dt>Trial number</dt><dd>{e.trial_number ?? "n/a (not a test of an idea)"}</dd>
          </dl>
          <h3>Run history</h3>
          <div className="small">{runs.map((r) => <div key={r.run_at}>{dateTime(r.run_at)} · <span className="mono">{r.code_version}</span> · {r.verdict}</div>)}</div>
        </div>
        <div>
          {e.kind === "descriptive" && (
            <CalibrationPlot series={(["T-24h", "T-1h"] as const).map((h, i) => ({
              name: h, color: i ? "--series-2" : "--series-1",
              points: m[h].table.map((b: any) => ({ x: b.avg_forecast, y: b.observed, n: b.n })),
            }))} />
          )}
          {(e.kind === "forecast" || e.kind === "trading rule") && (
            <Table rows={["T-24h", "T-1h"].filter((h) => m[h])} rowKey={(h) => h} cols={e.kind === "forecast" ? [
              { key: "h", label: "Horizon", render: (h) => h },
              { key: "n", label: "Markets", num: true, render: (h) => m[h].n },
              { key: "a", label: "Model Brier", num: true, render: (h) => num(m[h].brier_model, 4) },
              { key: "b", label: "Kalshi Brier", num: true, render: (h) => num(m[h].brier_kalshi, 4) },
              { key: "c", label: "Diff 95% CI", num: true, render: (h) => `[${num(m[h].diff_ci[0], 3)}, ${num(m[h].diff_ci[1], 3)}]` },
            ] : [
              { key: "h", label: "Horizon", render: (h) => h },
              { key: "n", label: "Trades", num: true, render: (h) => m[h].n },
              { key: "w", label: "Win rate", num: true, render: (h) => pct(m[h].win_rate, 0) },
              { key: "a", label: "Avg / contract", num: true, render: (h) => signedCents(m[h].avg_pnl) },
              { key: "c", label: "95% CI", num: true, render: (h) => (m[h].ci ? `${signedCents(m[h].ci[0])} to ${signedCents(m[h].ci[1])}` : "—") },
            ]} />
          )}
          {e.kind === "trading rule" && <p className="faint" style={{ marginTop: 8 }}>A high win rate is not an edge: a rule that wins 9 times in 10 can still lose money if each loss costs ~90¢.</p>}
          {e.kind === "backtest" && (
            <dl className="kv">
              <dt>Period</dt><dd>{m.period[0]} to {m.period[1]} ({m.months} months)</dd>
              <dt>Costs</dt><dd>{m.cost_bp} bp per $ traded</dd>
              {Object.entries(m.sharpe_diff_ci as Record<string, number[]>).map(([k, v]) => <Fragment key={k}><dt>Sharpe diff vs {k}</dt><dd>[{num(v[0])}, {num(v[1])}]</dd></Fragment>)}
              <dt>PSR vs zero</dt><dd>{pct(m.deflated_sharpe.psr_vs_zero, 0)}</dd>
              <dt>Deflated Sharpe</dt><dd>{pct(m.deflated_sharpe.dsr, 0)} after {m.deflated_sharpe.trials} trials</dd>
            </dl>
          )}
          {e.kind === "forward" && <p className="small">Forward scoring starts once recorded markets settle. Gate G4 needs 300+ resolved forecasts; at 20 to 40 brackets a month, that's mid-2027 at the earliest.</p>}
        </div>
      </div>
    </Card>
  );
}
