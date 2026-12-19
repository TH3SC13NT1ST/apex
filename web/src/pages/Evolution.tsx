import { Fragment, useMemo, useState, type ReactNode } from "react";
import { BookOpen, Bug, FlaskConical, Play, ScrollText, ShieldCheck, Trophy, TriangleAlert } from "lucide-react";
import { Banner, Card, Empty, Metric, PageHead, Seg, Status, Table, Tabs, type StatusTone } from "../components/ui";
import { Bars, CalibrationPlot } from "../components/Charts";
import { TimeChart, type Line } from "../components/TimeChart";
import { ago, date, dateTime, num, pct, signedCents } from "../lib/format";
import type { ServerStatus } from "../lib/api";
import type { AllData } from "../lib/types";
import type { BoardRow, EvolutionFile, Experiment, Knowledge, ProblemSummary } from "../lib/evolution";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "models", label: "Champion & challengers" },
  { id: "experiments", label: "Experiments" },
  { id: "mistakes", label: "Mistakes" },
  { id: "research", label: "Research memory" },
  { id: "diagnostics", label: "Diagnostics" },
  { id: "report", label: "Weekly report" },
];
const SERIES = ["--series-1", "--series-2", "--series-3", "--series-4", "--series-5"];

const f4 = (v: number | null | undefined) => num(v, 4);
const checkTone = (s: string): StatusTone => (s === "ok" ? "good" : s === "warn" ? "warn" : s === "fail" ? "bad" : "none");
const outcomeTone = (o: string): StatusTone =>
  o.startsWith("validated") ? "good" : o === "candidate" || o.startsWith("promising") ? "accent" : o.startsWith("collecting") || o.startsWith("inconclusive") ? "info" : "bad";

export function EvolutionPage({ data, tab, server, onRun }: { data: AllData; tab?: string; server: ServerStatus | null; onRun: () => void }) {
  const ev = data.evolution;
  const active = TABS.some((t) => t.id === tab) ? tab! : "overview";
  const running = !!server?.evolution?.running;
  const runBtn = server?.evolution ? (
    <button className="btn primary" onClick={onRun} disabled={!server.evolution.allowed || running}
      title={server.evolution.allowed ? "Run the weekly research cycle now (takes about a minute)" : "Only from this computer"}>
      <Play />{running ? "Research cycle running…" : "Run research cycle"}
    </button>
  ) : null;
  if (!ev || !ev.latest) {
    return (
      <div className="stack">
        <PageHead eyebrow="Research" title="Evolution Engine" actions={runBtn}
          lede="The weekly research loop: audit predictions, learn from mistakes, test new ideas against the champion, and report honestly." />
        <Empty boxed title="No research cycle has run yet">
          Run <code>python src/evolve.py run</code> from the repo root, or use the button above when the local server is running.
          It runs automatically every Sunday at 9:00 AM Central once scheduled.
        </Empty>
      </div>
    );
  }
  const L = ev.latest;
  return (
    <div className="stack">
      <PageHead eyebrow="Research" title="Evolution Engine" actions={runBtn}
        lede={<>APEX's weekly research loop. Every number below is computed from its own ledger; nothing is scored by hand, and nothing is promoted without your approval. Last cycle {ago(L.started_at)} ({L.trigger}).</>} />
      <Tabs items={TABS.map((t) => ({ ...t, href: `#/evolution/${t.id}`, count: t.id === "experiments" ? ev.experiments.length : t.id === "mistakes" ? ev.mistakes.total : undefined }))} active={active} />
      {active === "overview" && <Overview ev={ev} />}
      {active === "models" && <Models ev={ev} />}
      {active === "experiments" && <Experiments ev={ev} />}
      {active === "mistakes" && <Mistakes ev={ev} />}
      {active === "research" && <Research ev={ev} />}
      {active === "diagnostics" && <Diagnostics ev={ev} />}
      {active === "report" && <Report ev={ev} />}
    </div>
  );
}

const CPI = "kalshi_cpi_brackets";

/** Every modeled problem in the last cycle (older cycles only had headline CPI). */
function problemsOf(ev: EvolutionFile): Record<string, ProblemSummary> {
  const L = ev.latest!;
  if (L.problems && Object.keys(L.problems).length) return L.problems;
  return { [CPI]: { name: "CPI, headline m/m", series: "KXCPI", champion: ev.champion, data_fingerprint: L.data_fingerprint, dev: L.dev,
    forward_rows: L.forward_rows, leaderboard: L.leaderboard, patterns: L.patterns, forward_champion: L.forward_champion, dev_results: [], forward: L.forward } };
}

function ProblemPicker({ ev, value, onChange }: { ev: EvolutionFile; value: string; onChange: (v: string) => void }) {
  const P = problemsOf(ev);
  if (Object.keys(P).length < 2) return null;
  return <Seg value={value} onChange={onChange} label="Problem" options={Object.entries(P).map(([id, p]) => ({ value: id, label: p.name }))} />;
}

function champRow(ev: EvolutionFile): BoardRow | undefined {
  return ev.latest?.leaderboard.find((r) => r.model_id === ev.champion);
}

function Overview({ ev }: { ev: EvolutionFile }) {
  const L = ev.latest!;
  const champ = champRow(ev);
  const passedDev = ev.experiments.filter((e) => e.outcome === "candidate").length;
  const validated = ev.models.filter((m) => m.status === "validated").length;
  const pending = ev.approvals.filter((a) => a.status === "pending");
  const openIssues = ev.issues.filter((i) => i.status === "open");
  const others = L.leaderboard.filter((r) => r.model_id !== ev.champion && r.brier !== null).slice(0, 3);
  const lines: Line[] = [champ, ...others].filter(Boolean).map((r, i) => ({
    name: r!.model_id === ev.champion ? `${r!.name} (champion)` : r!.name, color: SERIES[i],
    points: (r!.monthly ?? []).map((m) => [`${m.month}-15`, m.brier] as [string, number]), markers: true,
  }));
  const calib = [champ, others[0]].filter(Boolean).map((r, i) => ({
    name: r!.name, color: SERIES[i], points: (r!.reliability_table ?? []).map((b) => ({ x: b.mean_p, y: b.freq, n: b.n })),
  }));
  const headline = validated
    ? `${validated} challenger(s) passed development and forward validation and await your approval.`
    : passedDev ? `${passedDev} challenger(s) passed the development gate and are waiting for forward data. No improvement is demonstrated until they pass on markets that settle after they were frozen.`
      : "No improvement has been demonstrated yet. Every challenger so far failed to beat the champion reliably.";
  return (
    <>
      <div className="metric-strip">
        <Metric label="Champion (headline CPI)" value={<span style={{ fontSize: 17 }}>{champ?.name ?? ev.champion}</span>} note={`Brier ${f4(champ?.brier)} on ${champ?.n ?? 0} dev contracts`} icon={<Trophy size={14} />} />
        <Metric label="Experiments (all time)" value={ev.trials_all_time} note={`${passedDev} passed dev · ${validated} validated · failures kept`} icon={<FlaskConical size={14} />} />
        <Metric label="Mistakes on file" value={ev.mistakes.total} note={`${ev.mistakes.confident_misses} confident misses`} icon={<Bug size={14} />} />
        <Metric label="Papers" value={ev.knowledge_stats.papers_summarized} note={`summarized · ${ev.knowledge_stats.papers_retrieved_unread} retrieved, not yet read`} icon={<BookOpen size={14} />} />
        <Metric label="Open issues" value={openIssues.length} tone={openIssues.length ? "neg" : null} note={`${ev.issues.length - openIssues.length} resolved`} icon={<TriangleAlert size={14} />} />
        <Metric label="Pending approvals" value={pending.length} note={pending.length ? "see Champion & challengers" : "nothing awaiting you"} icon={<ShieldCheck size={14} />} />
      </div>
      <Banner tone={validated ? "info" : "warn"}><b>Where APEX stands.</b> {headline}</Banner>
      <div className="grid cols-main-side">
        <Card title="What the last cycle learned" sub={`${L.id} · ${num(L.seconds, 1)} s`}>
          <ul className="small" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6 }}>
            {L.learned.map((x, i) => <li key={i}>{x}</li>)}
          </ul>
          <h3 className="small" style={{ margin: "14px 0 6px" }}>Upcoming research objectives</h3>
          <ul className="small muted" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 4 }}>
            {L.plan.map((x, i) => <li key={i}>{x}</li>)}
          </ul>
        </Card>
        <Card title="Schedule and safeguards">
          <div className="stack-sm small">
            <div>Runs every <b>{ev.schedule.weekday} at 9:00 AM Central</b>. Next: {dateTime(ev.schedule.next_run)}.</div>
            <div>Ledger: <Status status={ev.ledger_ok ? "good" : "bad"} label={ev.ledger_ok ? "tamper check passed" : "TAMPERING DETECTED"} /> {Object.values(ev.ledger).reduce((a, b) => a + b, 0)} records.</div>
            <ul className="muted" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 4 }}>
              {ev.guardrails.map((g) => <li key={g}>{g}</li>)}
            </ul>
          </div>
        </Card>
      </div>
      <div className="grid cols-2">
        <Card title="Model accuracy over time" sub="walk-forward Brier by month, lower is better">
          <TimeChart lines={lines} height={260} format={(v) => v.toFixed(3)} ariaLabel="Monthly Brier score by model" />
        </Card>
        <Card title="Calibration" sub="stated probability vs how often it happened">
          {calib.length ? <CalibrationPlot series={calib} xLabel="stated probability" /> : <Empty>No predictions yet.</Empty>}
        </Card>
      </div>
      <div className="grid cols-2">
        <Card title="Accuracy and coverage" sub="answering only the most confident share of contracts">
          <CoverageTable rows={[champ, others[0]].filter(Boolean) as BoardRow[]} />
          <p className="small muted" style={{ margin: "10px 0 0" }}>Accuracy always comes with its coverage, so abstaining can't pass for skill. AURC is the average error rate over all coverage levels (lower is better).</p>
        </Card>
        <Card title="Weekly improvement history" flush>
          <Table rows={[...ev.history].reverse()} rowKey={(h) => h.cycle} empty="No cycles yet."
            cols={[
              { key: "c", label: "Cycle", primary: true, render: (h) => <><div className="cell-main">{date(h.at)}</div><div className="cell-sub">{h.cycle}</div></> },
              { key: "b", label: "Champion Brier", num: true, render: (h) => f4(h.champion_brier) },
              { key: "x", label: "Tested", num: true, render: (h) => h.experiments },
              { key: "p", label: "Passed", num: true, render: (h) => h.passed },
              { key: "f", label: "Forward n", num: true, render: (h) => h.forward_rows },
              { key: "d", label: "Checks", render: (h) => h.diag_fail ? <Status status="bad" label={`${h.diag_fail} failed`} /> : h.diag_warn ? <Status status="warn" label={`${h.diag_warn} warning`} /> : <Status status="good" label="ok" /> },
            ]} />
        </Card>
      </div>
      <ProblemsCard ev={ev} />
    </>
  );
}

function ProblemsCard({ ev }: { ev: EvolutionFile }) {
  const P = problemsOf(ev);
  const skipped = Object.entries(ev.latest!.skipped_problems ?? {});
  const rows = Object.entries(P).map(([id, p]) => {
    const champ = p.leaderboard.find((r) => r.model_id === p.champion);
    const best = p.leaderboard.filter((r) => r.model_id !== p.champion && r.brier !== null).sort((a, b) => a.brier! - b.brier!)[0];
    const exps = ev.experiments.filter((e) => (e.problem ?? CPI) === id && e.cycle === ev.latest!.id && e.data === "dev walk-forward");
    return { id, p, champ, best, exps };
  });
  return (
    <Card title="Forecasting problems" sub="each has its own champion, experiments and gates; all share the locked holdout (events closing on or after 2025-09-01)" flush>
      <Table rows={rows} rowKey={(r) => r.id} cols={[
        { key: "n", label: "Problem", primary: true, render: (r) => <><div className="cell-main">{r.p.name}</div><div className="cell-sub">{r.p.series} · {r.p.dev.events} releases, {r.p.dev.first_month} to {r.p.dev.last_month}</div></> },
        { key: "c", label: "Champion (Brier)", render: (r) => <>{r.champ?.name ?? r.p.champion} <span className="faint">{f4(r.champ?.brier)}</span></> },
        { key: "b", label: "Best challenger (Brier)", render: (r) => r.best ? <>{r.best.name} <span className="faint">{f4(r.best.brier)}</span></> : "—" },
        { key: "e", label: "Tested this cycle", num: true, render: (r) => `${r.exps.length} (${r.exps.filter((e) => e.outcome === "candidate").length} passed)` },
        { key: "f", label: "Forward rows", num: true, render: (r) => r.p.forward_rows },
      ]} />
      {skipped.length > 0 && <div className="small muted" style={{ padding: "8px 14px" }}>Not modeled yet: {skipped.map(([id, why]) => `${ev.problem_names?.[id] ?? id} (${why})`).join("; ")}.</div>}
    </Card>
  );
}

function CoverageTable({ rows }: { rows: BoardRow[] }) {
  if (!rows.length || !rows[0].selective) return <Empty>No data.</Empty>;
  const cov = rows[0].selective.points.map((p) => p.coverage);
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th>Model</th>{cov.map((c) => <th key={c} className="num">{pct(c, 0)} answered</th>)}<th className="num">AURC</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.model_id}>
              <td>{r.name}</td>
              {r.selective!.points.map((p) => <td key={p.coverage} className="num">{pct(p.accuracy)}</td>)}
              <td className="num">{num(r.selective!.aurc, 3)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Models({ ev }: { ev: EvolutionFile }) {
  const [pid, setPid] = useState(CPI);
  const P = problemsOf(ev);
  const prob = P[pid] ?? P[CPI] ?? Object.values(P)[0];
  const L = { ...prob, leaderboard: prob.leaderboard };
  const champion = prob.champion;
  const pending = ev.approvals.filter((a) => a.status === "pending");
  const history = ev.champion_history.filter((h) => (h.problem ?? CPI) === pid);
  return (
    <>
      <ProblemPicker ev={ev} value={pid} onChange={setPid} />
      {pending.length > 0 && (
        <Banner tone="info">
          <b>{pending.length} promotion(s) await your decision.</b> Approve with <code>python src/evolve.py approve &lt;id&gt; --by Collin</code>, or reject with <code>reject &lt;id&gt; --by Collin --reason "…"</code>.
          {pending.map((p) => <div key={p.id} className="small"><code>{p.id}</code>: {p.model_id} would replace {p.replaces}.</div>)}
        </Banner>
      )}
      <Card title="Leaderboard" sub={`walk-forward on ${L.dev.rows} dev contracts, ${L.dev.first_month} to ${L.dev.last_month}; holdout locked`} flush>
        <Table rows={L.leaderboard} rowKey={(r) => r.model_id} initialSort={{ key: "b" }}
          cols={[
            { key: "m", label: "Model", primary: true, sort: (r) => r.name, render: (r) => <><div className="cell-main">{r.name}{r.model_id === champion && <> <Status status="accent" label="champion" /></>}</div><div className="cell-sub">{r.model_id} · {r.family} · {r.complexity} fitted params</div></> },
            { key: "b", label: "Brier", num: true, sort: (r) => r.brier, render: (r) => f4(r.brier) },
            { key: "l", label: "Log loss", num: true, sort: (r) => r.log_loss, render: (r) => f4(r.log_loss) },
            { key: "e", label: "ECE", num: true, sort: (r) => r.ece, render: (r) => num(r.ece, 3) },
            { key: "a", label: "Accuracy", num: true, sort: (r) => r.accuracy, render: (r) => pct(r.accuracy) },
            { key: "h", label: "T-1h / T-24h", num: true, render: (r) => `${num(r.by_horizon?.["T-1h"], 3)} / ${num(r.by_horizon?.["T-24h"], 3)}` },
            { key: "t", label: "Sim. trades (coverage)", num: true, sort: (r) => r.decisions.trades, render: (r) => `${r.decisions.trades} (${pct(r.decisions.coverage, 0)})` },
            { key: "p", label: "P&L/contract after fees", num: true, sort: (r) => r.decisions.pnl_per_contract ?? null, render: (r) => r.decisions.trades ? <span title={r.decisions.pnl_ci ? `95% CI ${signedCents(r.decisions.pnl_ci[0])} to ${signedCents(r.decisions.pnl_ci[1])}` : "too few trades for an interval"}>{signedCents(r.decisions.pnl_per_contract)}{r.decisions.trades < 20 && <span className="faint"> (n&lt;20)</span>}</span> : "—" },
            { key: "s", label: "Compute", num: true, sort: (r) => r.seconds, render: (r) => `${num(r.seconds, 2)} s` },
          ]} />
      </Card>
      <div className="grid cols-2">
        <Card title="Forward confirmation" sub="frozen challengers scored only on markets that settle after they froze">
          {L.forward.length ? (
            <Table rows={L.forward} rowKey={(f) => f.model_id} cols={[
              { key: "m", label: "Challenger", primary: true, render: (f) => <><div className="cell-main">{f.model_id}</div><div className="cell-sub">frozen {dateTime(f.frozen_at)}</div></> },
              { key: "n", label: "Contracts / releases", num: true, render: (f) => `${f.rows}/${f.needed.rows} · ${f.events}/${f.needed.events}` },
              { key: "s", label: "State", render: (f) => <Status status={outcomeTone(f.state)} label={f.state} /> },
            ]} />
          ) : <Empty>No challenger has passed the development gate, so nothing is waiting for forward data.</Empty>}
        </Card>
        <Card title="Model version history" sub="champion changes and rollbacks (append-only)">
          <div className="stack-sm small">
            <div>Current champion: <b>{champion}</b></div>
            {history.length ? history.map((h) => (
              <div key={h.recorded_at}>{dateTime(h.recorded_at)}: {h.previous} → <b>{h.model_id}</b> ({h.via}, by {h.decided_by})</div>
            )) : <div className="muted">No changes yet: the market price has been the champion since the engine started.</div>}
            {ev.models.length > 0 && <div className="muted">Registered versions: {ev.models.map((m) => `${m.id} (${m.status})`).join(", ")}</div>}
            <div className="muted">Roll back any time: <code>python src/evolve.py rollback --by Collin --problem {pid} [--to model_id]</code></div>
          </div>
        </Card>
      </div>
    </>
  );
}

function Experiments({ ev }: { ev: EvolutionFile }) {
  const [sel, setSel] = useState<Experiment | null>(null);
  return (
    <>
      <Card title="Experiment registry" sub="pre-registered before running; every result kept, failures included" flush>
        <Table rows={ev.experiments} rowKey={(e) => e.id} onRow={setSel} selected={sel?.id ?? null}
          search={(e) => `${e.model_id} ${e.verdict} ${e.cycle} ${e.data}`}
          cols={[
            { key: "m", label: "Experiment", primary: true, render: (e) => <><div className="cell-main">{e.model_id}</div><div className="cell-sub">{ev.problem_names?.[e.problem ?? CPI] ?? "CPI"} · {e.cycle} · {e.data} · vs {e.champion}</div></> },
            { key: "d", label: "Brier diff (95% CI)", num: true, sort: (e) => e.brier_diff ?? null, render: (e) => e.brier_diff == null ? "—" : `${e.brier_diff > 0 ? "+" : ""}${e.brier_diff.toFixed(4)} (${e.brier_ci?.map((v) => v.toFixed(3)).join(" to ")})` },
            { key: "p", label: "p (one-sided)", num: true, sort: (e) => e.p ?? null, render: (e) => num(e.p, 3) },
            { key: "h", label: "Holm", render: (e) => e.holm == null ? "—" : e.holm ? `significant of ${e.family_size}` : `no (of ${e.family_size})` },
            { key: "v", label: "Verdict", render: (e) => <Status status={outcomeTone(e.outcome)} label={e.verdict} /> },
          ]} />
      </Card>
      {sel && (
        <Card title={sel.id}>
          <div className="small stack-sm">
            <div><b>Hypothesis.</b> {sel.hypothesis ?? "—"}</div>
            <div><b>Success rule (set before running).</b> {sel.success_rule ?? "—"}</div>
            <div><b>Registered</b> {dateTime(sel.registered_at)} · <b>completed</b> {dateTime(sel.completed_at)} · {sel.n ?? "—"} paired contracts across {sel.events ?? "—"} releases</div>
            <div><b>Result.</b> {sel.verdict}</div>
          </div>
        </Card>
      )}
      <Card title="Reading the registry">
        <ul className="small muted" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6 }}>
          <li>Negative Brier difference = the challenger was more accurate than the champion on the same contracts.</li>
          <li>Intervals resample whole CPI releases, because brackets in one release share one outcome.</li>
          <li>Holm's correction raises the bar for every extra challenger tested in the same cycle.</li>
          <li>Passing on development months only freezes a challenger. It must win again on markets that settle after it was frozen, then you decide.</li>
        </ul>
      </Card>
    </>
  );
}

function Mistakes({ ev }: { ev: EvolutionFile }) {
  const m = ev.mistakes;
  const [pid, setPid] = useState(CPI);
  const P = problemsOf(ev);
  const L = P[pid] ?? P[CPI] ?? Object.values(P)[0];
  return (
    <>
      <div className="grid cols-2">
        <Card title="Mistakes by cause" sub={`${m.total} records`}>
          <Bars items={Object.entries(m.by_cause).map(([label, value]) => ({ label, value }))} format={(v) => String(Math.round(v))} ariaLabel="Mistakes by cause" />
        </Card>
        <Card title="Learnable pattern or ordinary uncertainty?" sub="champion's stated vs realized YES rate by segment" right={<ProblemPicker ev={ev} value={pid} onChange={setPid} />}>
          <Table rows={L.patterns} rowKey={(p) => p.segment} cols={[
            { key: "s", label: "Segment", primary: true, render: (p) => p.segment },
            { key: "n", label: "n", num: true, render: (p) => p.n },
            { key: "st", label: "Stated", num: true, render: (p) => pct(p.stated_yes) },
            { key: "r", label: "Realized", num: true, render: (p) => pct(p.realized_yes) },
            { key: "p", label: "p", num: true, render: (p) => num(p.p_value, 3) },
            { key: "v", label: "Verdict", render: (p) => <Status status={p.verdict.startsWith("learnable") ? "warn" : "good"} label={p.verdict} /> },
          ]} />
        </Card>
      </div>
      <Card title="Worst misses" sub="lowest probability given to what actually happened" flush>
        <Table rows={m.worst} rowKey={(x) => x.id} cols={[
          { key: "t", label: "Contract", primary: true, render: (x) => <><div className="cell-main">{x.ticker}</div><div className="cell-sub">{x.source} · {date(x.as_of)}{x.horizon_h ? ` · T-${x.horizon_h}h` : ""}</div></> },
          { key: "p", label: "Said YES", num: true, render: (x) => pct(x.predicted_yes) },
          { key: "o", label: "Outcome", render: (x) => String(x.outcome === 1 ? "YES" : x.outcome === 0 ? "NO" : x.outcome) },
          { key: "c", label: "Cause", render: (x) => x.cause },
          { key: "f", label: "Data flags", render: (x) => x.data_flags.join(", ") || "—" },
          { key: "v", label: "Prevention", render: (x) => <span className="small">{x.prevention}</span> },
        ]} />
      </Card>
    </>
  );
}

function Research({ ev }: { ev: EvolutionFile }) {
  const [kind, setKind] = useState("paper");
  const kinds = Object.keys(ev.knowledge_stats.by_kind).sort();
  const rows = useMemo(() => ev.knowledge.filter((k) => k.kind === kind), [ev.knowledge, kind]);
  const L = ev.latest!;
  return (
    <>
      <Card title={`Improvement ideas this cycle (${L.ideas.length})`} sub="score = impact × evidence × feasibility; runnable ideas become pre-registered experiments" flush>
        <Table rows={L.ideas} rowKey={(i) => i.id} initialSort={{ key: "r" }} cols={[
          { key: "r", label: "#", num: true, width: 44, sort: (i) => i.rank, render: (i) => i.rank },
          { key: "t", label: "Idea", primary: true, render: (i) => <><div className="cell-main">{i.link ? <a href={i.link} target="_blank" rel="noreferrer">{i.title}</a> : i.title}</div><div className="cell-sub">{i.rationale}</div></> },
          { key: "s", label: "Source", render: (i) => i.source },
          { key: "x", label: "Score", num: true, sort: (i) => i.score, render: (i) => num(i.score, 3) },
          { key: "st", label: "Status", render: (i) => <span className="small">{i.status}</span> },
        ]} />
      </Card>
      <Card title="Research memory" sub={`${ev.knowledge_stats.total} entries`} right={<Seg value={kind} onChange={setKind} options={kinds.map((k) => ({ value: k, label: `${k} (${ev.knowledge_stats.by_kind[k]})` }))} label="Kind" />} flush>
        <Table rows={rows} rowKey={(k) => k.id} search={(k) => `${k.title} ${k.summary} ${k.authors ?? ""}`} cols={[
          { key: "t", label: "Entry", primary: true, render: (k: Knowledge) => <><div className="cell-main">{k.link ? <a href={k.link} target="_blank" rel="noreferrer">{k.title}</a> : k.title}</div><div className="cell-sub">{[k.authors, k.year ?? k.published?.slice(0, 10)].filter(Boolean).join(" · ")}</div></> },
          { key: "s", label: "What it says", render: (k) => <span className="small">{k.summary}</span> },
          { key: "a", label: "Used in", render: (k) => <span className="small">{k.applied_in ?? "—"}</span> },
          { key: "st", label: "Status", render: (k) => <Status status={k.status === "summarized" || k.status === "in use" || k.status === "recorded" ? "good" : k.status === "retrieved" ? "info" : "none"} label={k.status === "retrieved" ? "retrieved, not read" : k.status} /> },
        ]} />
      </Card>
    </>
  );
}

function Diagnostics({ ev }: { ev: EvolutionFile }) {
  const L = ev.latest!;
  return (
    <>
      <Card title="Self-checks, last cycle" flush>
        <Table rows={L.diagnostics} rowKey={(d) => d.id} cols={[
          { key: "n", label: "Check", primary: true, render: (d) => d.name },
          { key: "s", label: "Status", render: (d) => <Status status={checkTone(d.status)} label={d.status} /> },
          { key: "d", label: "Finding", render: (d) => <span className="small">{d.detail}</span> },
          { key: "t", label: "Time", num: true, render: (d) => `${num(d.seconds, 2)} s` },
        ]} />
      </Card>
      <div className="grid cols-2">
        <Card title="Bugs and issues found" sub="open until a later cycle's check passes" flush>
          <Table rows={ev.issues} rowKey={(i) => i.check} empty="No issue found so far." cols={[
            { key: "n", label: "Issue", primary: true, render: (i) => <><div className="cell-main">{i.name}</div><div className="cell-sub">{i.detail}</div></> },
            { key: "f", label: "First seen", render: (i) => i.first_seen },
            { key: "s", label: "Status", render: (i) => <Status status={i.status === "open" ? "warn" : "good"} label={i.status} /> },
          ]} />
        </Card>
        <Card title="Data quality" sub="objective components, no blended score" flush>
          <Table rows={L.data_quality} rowKey={(d) => d.source} cols={[
            { key: "s", label: "Source", primary: true, render: (d) => d.source },
            { key: "r", label: "Rows", num: true, render: (d) => d.rows.toLocaleString() },
            { key: "h", label: "Age", num: true, render: (d) => d.hours_since_update == null ? "—" : `${num(d.hours_since_update, 0)} h` },
            { key: "v", label: "Valid", num: true, render: (d) => pct(d.valid_share) },
            { key: "c", label: "Checks", num: true, render: (d) => <Status status={d.checks_passed === d.checks_total ? "good" : "warn"} label={`${d.checks_passed}/${d.checks_total}`} /> },
          ]} />
        </Card>
      </div>
      <Card title="Automated fixes" sub="a failed, fixable check gets its own branch with a fix and a regression test; nothing is merged without your review" flush>
        <Table rows={ev.fixes ?? []} rowKey={(f) => f.id} empty="No fix attempted yet: no fixable check has failed since automated fixes started." cols={[
          { key: "c", label: "Check", primary: true, render: (f) => <><div className="cell-main">{f.check}</div><div className="cell-sub">{f.issue}</div></> },
          { key: "b", label: "Branch", render: (f) => f.compare_url ? <a href={f.compare_url} target="_blank" rel="noreferrer">{f.branch}</a> : <code className="small">{f.branch}</code> },
          { key: "s", label: "Status", render: (f) => <Status status={f.status.startsWith("ready") || f.status.startsWith("validated") ? "good" : f.status.startsWith("failed") ? "bad" : "none"} label={f.status} /> },
          { key: "n", label: "What it found", render: (f) => <span className="small">{f.summary || f.tests || "—"}</span> },
          { key: "t", label: "When", render: (f) => date(f.recorded_at) },
        ]} />
      </Card>
      <Card title="Cycle steps" sub={L.id}>
        <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
          {L.steps.map((s) => <Status key={s.step} status={s.ok ? "good" : "bad"} label={`${s.step} · ${num(s.seconds, 1)} s`} title={s.error} />)}
        </div>
      </Card>
    </>
  );
}

function Report({ ev }: { ev: EvolutionFile }) {
  return (
    <Card title="Latest weekly report" icon={<ScrollText size={16} />} sub={`${ev.reports.length} report(s) on file in data/evolution/reports/`}>
      {ev.report_latest ? <Markdown text={ev.report_latest} /> : <Empty>No report yet.</Empty>}
    </Card>
  );
}

/** Just enough Markdown for the generated reports: headings, bullets, tables, bold and code. */
function Markdown({ text }: { text: string }) {
  const out: ReactNode[] = [];
  const lines = text.split("\n");
  const inline = (s: string) => s.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g).map((p, i) =>
    p.startsWith("**") ? <b key={i}>{p.slice(2, -2)}</b> : p.startsWith("`") ? <code key={i}>{p.slice(1, -1)}</code> : p.startsWith("*") && p.length > 2 ? <i key={i}>{p.slice(1, -1)}</i> : <Fragment key={i}>{p}</Fragment>);
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (l.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].startsWith("|")) {
        if (!/^\|[-| ]+\|$/.test(lines[i])) rows.push(lines[i].slice(1, -1).split("|").map((c) => c.trim()));
        i++;
      }
      i--;
      out.push(
        <div className="table-wrap" key={i}><table><thead><tr>{rows[0].map((c, j) => <th key={j}>{c}</th>)}</tr></thead>
          <tbody>{rows.slice(1).map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j}>{inline(c)}</td>)}</tr>)}</tbody></table></div>);
    } else if (l.startsWith("# ")) out.push(<h2 key={i}>{inline(l.slice(2))}</h2>);
    else if (l.startsWith("## ")) out.push(<h3 key={i} style={{ marginTop: 18 }}>{inline(l.slice(3))}</h3>);
    else if (/^\s*- /.test(l)) out.push(<div key={i} className="small" style={{ paddingLeft: l.startsWith("  ") ? 28 : 12, textIndent: -10 }}>• {inline(l.replace(/^\s*- /, ""))}</div>);
    else if (l.trim()) out.push(<p key={i} className="small" style={{ margin: "6px 0" }}>{inline(l)}</p>);
  }
  return <div className="stack-sm">{out}</div>;
}

