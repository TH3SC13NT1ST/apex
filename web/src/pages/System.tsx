import { Fragment } from "react";
import { Card, Freshness, Status, Table, Tile } from "../components/ui";
import { ago, dateTime, num } from "../lib/format";
import type { AllData } from "../lib/types";

export function SystemPage({ data }: { data: AllData }) {
  const s = data.system;
  const lastPipe = s.pipeline_runs[0];
  return (
    <div className="stack">
      <div className="topbar">
        <div>
          <h1>System health</h1>
          <div className="sub">The daily collector records every open Kalshi market in six series plus the Cleveland Fed nowcast at 7:00 AM Central, then the pipeline ingests, settles, paper-trades, re-runs research and rebuilds this site.</div>
        </div>
        <Status status={s.status === "ok" ? "good" : "warn"} label={s.status === "ok" ? "Healthy" : "Degraded"} />
      </div>
      {s.missed_days.length > 0 && <div className="banner bad"><b>Missed collection periods:</b> {s.missed_days.join(", ")}</div>}
      <div className="grid cols-4">
        <Tile label="Last successful collection" value={ago(s.last_successful_collection)} note={dateTime(s.last_successful_collection)} />
        <Tile label="Last pipeline run" value={lastPipe ? (lastPipe.status === "ok" ? "OK" : "Error") : "—"} tone={lastPipe && lastPipe.status !== "ok" ? "down" : null} note={dateTime(lastPipe?.run_at)} />
        <Tile label="Missed days" value={s.missed_days.length} tone={s.missed_days.length ? "down" : null} note="since collection began" />
        <Tile label="Latest ETF close on file" value={s.last_etf_price_date ?? "—"} />
      </div>
      <div className="grid cols-2">
        <Card title="Collection runs" right={<Freshness at={s.last_successful_collection} />}>
          <Table rows={s.collection_runs} rowKey={(r) => r.run_id} cols={[
            { key: "t", label: "Recorded", render: (r) => <span className="small">{dateTime(r.recorded_at)}</span>, sort: (r) => r.recorded_at },
            { key: "src", label: "Source", render: (r) => r.source },
            { key: "s", label: "Status", render: (r) => <Status status={r.status === "ok" ? "good" : r.status === "partial" ? "warn" : "bad"} label={r.status} /> },
            { key: "n", label: "Markets", num: true, render: (r) => num(Object.entries(r.counts).filter(([k]) => k.startsWith("KX")).reduce((a, [, v]) => a + v, 0), 0) },
            { key: "e", label: "Errors", render: (r) => <span className="small down">{r.errors.join("; ")}</span> },
          ]} initialSort={{ key: "t", desc: true }} />
        </Card>
        <Card title="Pipeline runs">
          <Table rows={s.pipeline_runs} rowKey={(r) => r.run_at} cols={[
            { key: "t", label: "Run", render: (r) => <span className="small">{dateTime(r.run_at)}</span> },
            { key: "s", label: "Status", render: (r) => <Status status={r.status === "ok" ? "good" : "bad"} label={r.status} /> },
            { key: "st", label: "Steps", render: (r) => (
              <div className="row" style={{ gap: 4 }}>
                {Object.entries(r.steps).map(([k, v]) => <span key={k} className={`badge ${v.ok ? "good" : "bad"}`} title={typeof v.detail === "string" ? v.detail : JSON.stringify(v.detail)}>{k}</span>)}
              </div>
            ) },
          ]} />
        </Card>
      </div>
      <div className="grid cols-2">
        <Card title="Notifications">
          <Table rows={s.notifications} rowKey={(n) => String(n.id)} empty="No notifications yet." cols={[
            { key: "t", label: "When", render: (n) => <span className="small">{dateTime(n.created_at)}</span> },
            { key: "l", label: "Level", render: (n) => <Status status={n.level === "error" ? "bad" : n.level === "warning" ? "warn" : "info"} label={n.kind} /> },
            { key: "m", label: "Message", render: (n) => <span className="small">{n.message}</span> },
          ]} />
        </Card>
        <Card title="Stored data">
          <dl className="kv">
            {Object.entries(s.row_counts).map(([k, v]) => <Fragment key={k}><dt>{k.replace(/_/g, " ")}</dt><dd>{num(v, 0)}</dd></Fragment>)}
          </dl>
          <p className="faint" style={{ marginTop: 10 }}>Raw API responses are kept unedited; the database is rebuilt from them with <code>python src/pipeline.py --rebuild</code>. Unique keys make every load idempotent, so the same quote recorded twice is stored once.</p>
        </Card>
      </div>
    </div>
  );
}
