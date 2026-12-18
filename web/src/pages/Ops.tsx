import { Fragment } from "react";
import { CalendarClock, Database, HardDrive, RefreshCw, Server, TriangleAlert } from "lucide-react";
import { Banner, Card, Empty, Metric, PageHead, Status, Table } from "../components/ui";
import { ago, bytes, dateTime } from "../lib/format";
import { useNow } from "../lib/hooks";
import type { ServerStatus } from "../lib/api";
import type { AllData, CollectionRun } from "../lib/types";

const DAY = 86400000;
const FRESH_LABEL: Record<string, string> = { kalshi_quotes: "Kalshi quotes", cpi_nowcast: "CPI nowcast", etf_closes: "ETF closes", settlements: "Kalshi settlements" };
const STALE_HOURS: Record<string, number> = { kalshi_quotes: 30, cpi_nowcast: 30, etf_closes: 100, settlements: 24 * 40 };

export function OpsPage({ data, server, onRefresh }: { data: AllData; server: ServerStatus | null; onRefresh: () => void }) {
  const now = useNow(30000);
  const s = data.system;
  const runs = s.collection_runs;
  const pipe = s.pipeline_runs;
  const errors = [
    ...runs.flatMap((r) => r.errors.map((e) => ({ at: r.recorded_at, where: `collection (${r.source})`, text: e }))),
    ...pipe.flatMap((p) => Object.entries(p.steps).filter(([, st]) => !st.ok).map(([k, st]) => ({ at: p.run_at, where: `pipeline step ${k}`, text: typeof st.detail === "string" ? st.detail : JSON.stringify(st.detail) }))),
  ].sort((a, b) => b.at.localeCompare(a.at));
  const sched = s.schedule;
  // The export can be older than the next run it names; roll forward to the next 7:00 after now,
  // and flag a scheduled run that passed without a newer collection.
  let nextRun = sched?.nominal_next_run;
  let missedRun: string | null = null;
  if (nextRun) {
    let t = new Date(nextRun).getTime();
    if (t < now && s.last_successful_collection && new Date(s.last_successful_collection).getTime() < t) missedRun = nextRun;
    while (t < now) t += DAY;
    nextRun = new Date(t).toISOString();
  }
  const firstRun = runs.length ? runs[runs.length - 1].recorded_at : null;

  // Uptime: one cell per day for the last 30 days.
  const days = Array.from({ length: 30 }, (_, i) => new Date(now - (29 - i) * DAY).toISOString().slice(0, 10));
  const cell = (d: string) => {
    if (s.missed_days.includes(d)) return "missed";
    const rs = runs.filter((r) => r.recorded_at.slice(0, 10) === d);
    if (rs.some((r) => r.status === "ok")) return rs.some((r) => r.errors.length) ? "partial" : "ok";
    if (rs.length) return "missed";
    return "";
  };
  const covered = days.filter((d) => firstRun && d >= firstRun.slice(0, 10));
  const okDays = covered.filter((d) => cell(d) === "ok" || cell(d) === "partial").length;

  const apis = [
    { name: "Kalshi public API", ok: !errors.some((e) => /kalshi/i.test(e.text)), used: "market quotes and settlements, read-only" },
    { name: "Cleveland Fed nowcast", ok: !errors.some((e) => /nowcast|cleveland/i.test(e.text)), used: "CPI nowcast" },
    { name: "Yahoo Finance", ok: !errors.some((e) => /yahoo|etf/i.test(e.text)), used: "ETF adjusted closes" },
  ];
  const fr = s.freshness ?? {};
  const st = s.storage;
  return (
    <div className="stack">
      <PageHead
        title="Operations"
        lede="Is the data collection healthy? Everything here is a daily snapshot read from the pipeline's own records. Nothing on this dashboard is a live feed."
        actions={server ? (
          <button className="btn" onClick={onRefresh} disabled={!server.refresh.allowed || server.refresh.running}
            title={server.refresh.allowed ? "Runs the same pipeline as the daily task" : "Manual refresh works only on the laptop itself"}>
            <RefreshCw className={server.refresh.running ? "spin" : ""} />{server.refresh.running ? "Collecting…" : "Collect now"}
          </button>
        ) : undefined}
      />
      {s.status !== "ok" && <Banner tone="bad"><b>Collection needs attention.</b> Status is "{s.status}". Check the errors below.</Banner>}
      {s.hours_since_collection !== null && s.hours_since_collection > 30 && <Banner tone="warn">The last successful collection was {ago(s.last_successful_collection, now)}. Is the laptop on and signed in at 7:00 AM?</Banner>}
      {missedRun && <Banner tone="warn"><b>A scheduled run was missed.</b> The {dateTime(missedRun)} collection didn't happen (the laptop was probably asleep or signed out). It will catch up at the next sign-in, or use Collect now.</Banner>}
      <div className="metric-strip">
        <Metric label="Last successful collection" value={ago(s.last_successful_collection, now)} note={dateTime(s.last_successful_collection)} />
        <Metric label="Next scheduled run" value={nextRun ? relTo(nextRun, now) : "—"} note={sched ? `${sched.time_local} ${sched.timezone.replace("America/", "")} daily` : "schedule unknown"} />
        <Metric label="Uptime" value={covered.length ? `${okDays} / ${covered.length} days` : "—"} note="since collection began, last 30 days" />
        <Metric label="Missed days" value={s.missed_days.length} tone={s.missed_days.length ? "neg" : null} note={s.missed_days.slice(-3).join(", ") || "none"} />
        <Metric label="Errors logged" value={errors.length} tone={errors.length ? "neg" : null} note="in the exported runs" />
      </div>

      <Card title="Collection uptime" sub="last 30 days" icon={<CalendarClock />}>
        <div className="uptime" role="img" aria-label={`${okDays} of ${covered.length} days collected`}>
          {days.map((d) => <div key={d} className={cell(d)} title={`${d}: ${cell(d) || "before collection began"}`} />)}
        </div>
        <div className="legend" style={{ marginTop: 10 }}>
          <span><i style={{ background: "var(--pos)" }} />collected</span>
          <span><i style={{ background: "var(--warn)" }} />collected with errors</span>
          <span><i style={{ background: "var(--neg)" }} />missed</span>
          <span><i style={{ background: "var(--surface-3)" }} />before collection began</span>
        </div>
      </Card>

      <div className="grid cols-2">
        <Card title="Data freshness" icon={<Database />} flush>
          <Table rows={Object.entries(fr)} rowKey={([k]) => k} cols={[
            { key: "k", label: "Feed", primary: true, render: ([k, v]) => <><div className="cell-main">{FRESH_LABEL[k] ?? k}</div><div className="cell-sub">{v.source}</div></> },
            { key: "c", label: "Cadence", render: ([, v]) => v.cadence },
            { key: "l", label: "Latest", render: ([k, v]) => {
              const h = v.latest ? (now - new Date(v.latest).getTime()) / 3600000 : null;
              return <Status status={h === null ? "none" : h > (STALE_HOURS[k] ?? 30) ? "warn" : "good"} label={v.latest ? ago(v.latest, now) : "none yet"} title={v.latest ?? ""} />;
            } },
          ]} empty="Freshness isn't in this export yet." />
          <div className="card-foot">"Snapshot" means recorded once a day by the collector, not streamed. Settlements arrive monthly, when markets resolve.</div>
        </Card>
        <Card title="Schedule" icon={<Server />}>
          {sched ? (
            <dl className="kv">
              <dt>Task</dt><dd>{sched.task}</dd>
              <dt>Registered</dt><dd>{sched.registered === null ? "unknown (exported on another machine)" : sched.registered ? <Status status="good" label="yes" /> : <Status status="bad" label="not found" />}</dd>
              <dt>Runs</dt><dd>daily at {sched.time_local} ({sched.timezone})</dd>
              <dt>Catch-up</dt><dd>{sched.catch_up_if_missed ? "runs at next logon if the laptop was off" : "no catch-up configured"}</dd>
              {Object.entries(sched.detail).map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}
            </dl>
          ) : <Empty>Schedule details aren't in this export.</Empty>}
          <p className="faint" style={{ margin: "8px 0 0" }}>The task runs only while you're signed in ("Interactive only"), so the laptop has to be on and logged in, or it catches up the next time you sign in.</p>
        </Card>
      </div>

      <Card title="Collection runs" flush>
        <Table rows={runs} rowKey={(r) => r.run_id} initialSort={{ key: "t", desc: true }} pageSize={15} cols={[
          { key: "t", label: "Recorded", primary: true, sort: (r) => r.recorded_at, render: (r) => <><div className="cell-main">{dateTime(r.recorded_at)}</div><div className="cell-sub mono">{r.run_id}</div></> },
          { key: "s", label: "Source", render: (r) => r.source },
          { key: "st", label: "Status", render: (r) => <Status status={r.status === "ok" ? (r.errors.length ? "warn" : "good") : "bad"} label={r.status} /> },
          { key: "c", label: "Records", render: (r) => <span className="small">{countText(r)}</span> },
          { key: "e", label: "Errors", num: true, render: (r) => r.errors.length },
        ]} empty="No collection runs recorded yet." />
      </Card>

      <div className="grid cols-2">
        <Card title="Pipeline runs" flush>
          <Table rows={pipe} rowKey={(p) => p.run_at} initialSort={{ key: "t", desc: true }} pageSize={10} cols={[
            { key: "t", label: "Run", primary: true, sort: (p) => p.run_at, render: (p) => dateTime(p.run_at) },
            { key: "s", label: "Status", render: (p) => <Status status={p.status === "ok" ? "good" : "bad"} label={p.status} /> },
            { key: "st", label: "Steps", render: (p) => <span className="small">{Object.entries(p.steps).map(([k, v]) => `${v.ok ? "✓" : "✗"} ${k}`).join("  ")}</span> },
          ]} empty="No pipeline runs recorded yet." />
        </Card>
        <Card title="Errors and failed jobs" icon={<TriangleAlert />} flush>
          <Table rows={errors} rowKey={(e) => e.at + e.text} cols={[
            { key: "t", label: "When", primary: true, render: (e) => dateTime(e.at) },
            { key: "w", label: "Where", render: (e) => e.where },
            { key: "x", label: "Message", render: (e) => <span className="small mono">{e.text}</span> },
          ]} empty="No errors in the recorded runs." />
        </Card>
      </div>

      <div className="grid cols-3">
        <Card title="Sources" flush>
          <Table rows={apis} rowKey={(a) => a.name} cols={[
            { key: "n", label: "API", primary: true, render: (a) => <><div className="cell-main">{a.name}</div><div className="cell-sub">{a.used}</div></> },
            { key: "s", label: "Last run", render: (a) => <Status status={a.ok ? "good" : "bad"} label={a.ok ? "no errors" : "errors"} /> },
          ]} />
          <div className="card-foot">Availability is inferred from the errors in recorded runs; APEX doesn't ping these services between runs.</div>
        </Card>
        <Card title="Storage and backup" icon={<HardDrive />}>
          {st ? (
            <dl className="kv">
              <dt>Database</dt><dd>{bytes(st.database_bytes)} (rebuildable from raw files)</dd>
              <dt>Raw files</dt><dd>{st.raw.files} files, {bytes(st.raw.bytes)}</dd>
              <dt>Live snapshots</dt><dd>{st.live.files} files, {bytes(st.live.bytes)}</dd>
              <dt>State files</dt><dd>{st.state.length} (paper ledger, experiments, notifications)</dd>
              <dt>Backup</dt><dd>{st.backup.git_repo ? <>git in data/, last commit {st.backup.last_commit ?? "none"}{st.backup.remote ? ", pushed to a private remote" : ", no remote"}</> : <Status status="warn" label="no backup configured" />}</dd>
            </dl>
          ) : <Empty>Storage details aren't in this export.</Empty>}
          {st && !st.backup.git_repo && <p className="faint" style={{ margin: "8px 0 0" }}>The data folder only exists on this laptop. Copying data/ to an external drive or private cloud folder now and then protects the paper ledger.</p>}
        </Card>
        <Card title="Database rows">
          <dl className="kv">{Object.entries(s.row_counts).map(([k, v]) => <Fragment key={k}><dt>{k.replace(/_/g, " ")}</dt><dd className="mono">{v.toLocaleString()}</dd></Fragment>)}</dl>
          <p className="faint" style={{ margin: "8px 0 0" }}>Exported {dateTime(s.generated_at)}. Charts use lightweight-charts by TradingView.</p>
        </Card>
      </div>

      <Card title="Notifications" flush>
        <Table rows={s.notifications} rowKey={(n) => String(n.id)} initialSort={{ key: "t", desc: true }} pageSize={10} cols={[
          { key: "t", label: "When", primary: true, sort: (n) => n.created_at, render: (n) => dateTime(n.created_at) },
          { key: "l", label: "Level", render: (n) => <Status status={n.level === "error" ? "bad" : n.level === "warning" ? "warn" : "info"} label={n.level} /> },
          { key: "k", label: "Kind", render: (n) => n.kind },
          { key: "m", label: "Message", render: (n) => <span className="small">{n.message}</span> },
        ]} empty="No notifications." />
      </Card>
    </div>
  );
}

function countText(r: CollectionRun) {
  return Object.entries(r.counts).map(([k, v]) => `${k} ${v}`).join(" · ");
}

function relTo(iso: string, now: number) {
  const ms = new Date(iso).getTime() - now;
  if (ms <= 0) return "due now";
  const h = Math.floor(ms / 3600000);
  const m = Math.round((ms % 3600000) / 60000);
  return h >= 24 ? `in ${Math.round(h / 24)} days` : h ? `in ${h} h ${m} min` : `in ${m} min`;
}
