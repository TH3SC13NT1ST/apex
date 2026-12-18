import { Lock } from "lucide-react";
import { Card, DataTag, Metric, PageHead, Table, Verdict } from "../components/ui";
import { Evidence, ExperimentMeta, KIND_LABEL, headline } from "../components/Evidence";
import { REGISTRY } from "../lib/registry";
import { date, dateTime } from "../lib/format";
import type { AllData } from "../lib/types";

export function ResearchPage({ data, focus }: { data: AllData; focus?: string }) {
  const r = data.research;
  const tested = r.experiments.filter((e) => ["forecast", "trading rule", "backtest"].includes(e.kind));
  const edge = tested.filter((e) => e.verdict === "evidence of an edge" || e.verdict === "beats the market").length;
  const worse = tested.filter((e) => e.verdict.startsWith("worse") || e.verdict.startsWith("loses")).length;
  const sel = r.experiments.find((e) => e.id === focus);
  return (
    <div className="stack">
      <PageHead
        eyebrow={<DataTag kind="backtest" text="Development data" />}
        title="Experiments"
        lede="Every idea tested so far, recomputed from raw data by the same code that produced the research log. Failures are listed exactly like successes."
        actions={<span className="faint">recomputed {dateTime(r.experiments[0]?.run_at)}</span>}
      />
      <div className="metric-strip">
        <Metric label="Ideas tested (trials)" value={r.trial_count} note="each one raises the bar for the next" />
        <Metric label="With evidence of an edge" value={edge} note="95% interval clear of zero, after fees" />
        <Metric label="Worse than the market" value={worse} tone={worse ? "neg" : null} />
        <Metric label="CPI holdout" value={<span className="row tight"><Lock size={18} />Locked</span>} note="events closing on or after Sep 1, 2025 stay unopened" />
      </div>
      {sel && (
        <Card title={sel.title} id="detail" right={<Verdict v={sel.verdict} />}>
          <div className="grid cols-main-side">
            <div className="stack-sm">
              <p className="small" style={{ margin: 0 }}><b>Method.</b> {sel.method}</p>
              <Evidence e={sel} />
            </div>
            <div className="stack-sm">
              <ExperimentMeta e={sel} runs={r.runs.filter((x) => x.experiment_id === sel.id)} />
              {REGISTRY.filter((g) => g.experiments.includes(sel.id)).map((g) => <a key={g.id} href={`#/strategies/${g.id}`} className="small">Strategy page: {g.name}</a>)}
            </div>
          </div>
        </Card>
      )}
      <Card title="All experiments" flush>
        <Table rows={r.experiments} rowKey={(e) => e.id} selected={sel?.id ?? null}
          onRow={(e) => { window.location.hash = `#/research/${e.id}`; }}
          search={(e) => `${e.title} ${e.kind} ${e.verdict} ${e.family}`}
          initialSort={{ key: "n", desc: false }}
          cols={[
            { key: "n", label: "#", num: true, width: 48, render: (e) => e.trial_number ?? "—", sort: (e) => e.trial_number ?? 99 },
            { key: "t", label: "Experiment", primary: true, sort: (e) => e.title, render: (e) => <><div className="cell-main">{e.title}</div><div className="cell-sub">{KIND_LABEL[e.kind] ?? e.kind} · {e.family.toUpperCase()} · first run {date(e.first_run)}</div></> },
            { key: "h", label: "Result", render: (e) => <span className="small">{headline(e)}</span> },
            { key: "v", label: "Verdict", render: (e) => <Verdict v={e.verdict} />, sort: (e) => e.verdict },
          ]}
        />
      </Card>
      <Card title="How to read this">
        <ul className="small muted" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6 }}>
          <li><b>Brier score</b>: average squared error of a probability forecast. 0 is perfect, 0.25 is a coin flip. Lower is better.</li>
          <li><b>95% interval</b>: computed by resampling whole months, because the brackets in one month all depend on the same print and aren't independent.</li>
          <li><b>"No evidence of an edge"</b> means the interval includes zero. It does not mean the strategy is safe, only that the data can't tell it from luck.</li>
          <li><b>Costs</b>: Kalshi rules pay the quoted ask (or 1 − bid) plus the taker fee; ETF backtests pay 10 bp of every dollar traded.</li>
          <li><b>Deflated Sharpe ratio</b>: the probability that a Sharpe ratio beats the best one luck alone would produce across all the trials run. 95% is the usual bar.</li>
          <li><b>Overfitting</b>: the trial count feeds the deflated Sharpe ratio, and the CPI holdout is kept unopened so one clean test remains.</li>
        </ul>
      </Card>
    </div>
  );
}
