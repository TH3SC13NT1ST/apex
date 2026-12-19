import { useEffect, useState } from "react";
import { Activity, Bot, Radio, ShieldCheck, TriangleAlert } from "lucide-react";
import { Banner, Card, Empty, Metric, PageHead, Status, Table } from "../components/ui";
import { Bars } from "../components/Charts";
import { loadFile, rememberedKey } from "../lib/data";
import { ago, dateTime, num, pct, signedCents } from "../lib/format";

// Shape of web/public/data/monitor.json, written by src/monitor.py (the recorder refreshes it every 10 minutes).
type Uptime = { hours: number; share: number | null; since: string; down_minutes: number };
type Gap = { from: string; to: string; seconds: number };
type Mover = { ticker: string; series: string; close: string; from_mid: number; mid: number; change: number; volume_24h?: string; at: string };
type Alert = { t: string; ticker: string; series: string; mid: number; from_mid: number; kind: string };
type Closing = { ticker: string; series: string; close: string; mid: number; bid: string; ask: string; updated: string };
type TradeRow = { mode: string; strategy: string; filled: number; refused: number; open_risk: number; settled: number; pnl: number; wins: number };
type Order = { id: string; mode: string; strategy: string; ticker: string; side: string; contracts: number; price: number; cost: number; status: string; reasons?: string[]; p_yes_model?: number; market_mid?: number; at: string };
type FreqTest = { faster: string; slower: string; brier_diff: number; ci: [number, number]; p: number; holm_significant: boolean; n?: number };
export type MonitorFile = {
  generated_at: string;
  recorder: { started_at?: string; last_ok?: string; cycles?: number; errors?: number; last_error?: string | null; markets?: number; source?: string;
    last_cycle?: { changed: number; books: number; alerts: number; near_close: number; auto_orders?: number };
    uptime_24h: Uptime; uptime_7d: Uptime; gaps: Gap[]; trader_error?: string };
  updates_24h: number; updates_by_hour: { hour: string; n: number }[]; markets_seen_24h: number;
  movers_24h: Mover[]; alerts: Alert[]; closing_48h: Closing[];
  trading?: { strategies?: TradeRow[]; live_enabled?: boolean; stop_file?: boolean; caps?: { per_order: number; per_day: number; total_open: number }; recent?: Order[]; error?: string };
  research?: { last_cycle?: string; at?: string; next_run?: string; learned?: string[]; weaknesses?: string[]; candidates?: { id: string; frozen_at: string }[]; mistakes_total?: number; error?: string };
  frequency_experiment?: { rows: number; events: number; contracts: number; observers: Record<string, { brier: number; median_age_min: number }>; comparisons: FreqTest[] } | null;
};

const ageMin = (iso?: string | null) => (iso ? (Date.now() - new Date(iso).getTime()) / 60000 : Infinity);

export function MonitorPage() {
  const [m, setM] = useState<MonitorFile | null | undefined>(undefined);
  useEffect(() => {
    let alive = true;
    const pull = () => loadFile<MonitorFile>("monitor", rememberedKey()).then((d) => alive && setM(d)).catch(() => alive && setM(null));
    pull();
    const id = window.setInterval(pull, 60_000);
    return () => { alive = false; window.clearInterval(id); };
  }, []);

  const head = <PageHead eyebrow="Monitor" title="Live monitor"
    lede="What APEX is watching right now: every change in the markets it tracks, unusual moves, automatic paper trades, and what the research engine is testing. Updates every few minutes while the recorder runs." />;
  if (m === undefined) return <div className="stack">{head}</div>;
  if (m === null) return (
    <div className="stack">{head}
      <Empty boxed title="The continuous recorder has not written anything yet">
        It runs as the Windows task "APEX continuous recorder" (register it with <code>scripts\register_stream_task.ps1</code>) and refreshes this page every 10 minutes.
      </Empty>
    </div>
  );
  const r = m.recorder;
  const lag = ageMin(r.last_ok);
  const live = lag < 3;
  const t = m.trading ?? {};
  return (
    <div className="stack">
      {head}
      {!live && <Banner tone="warn">The recorder's last successful pass was {ago(r.last_ok ?? null)}. The laptop may be asleep or offline; the gap is logged and shown below.</Banner>}
      <div className="grid cols-4">
        <Metric label="Recorder" value={<Status status={live ? "good" : "warn"} label={live ? "recording" : "paused"} />} note={`${r.source ?? ""} · last pass ${ago(r.last_ok ?? null)}`} icon={<Radio size={14} />} />
        <Metric label="Uptime, last 24 h" value={pct(r.uptime_24h.share)} note={`${r.uptime_24h.down_minutes} min missing · 7 days ${pct(r.uptime_7d.share)}`} icon={<Activity size={14} />} />
        <Metric label="Changes recorded, 24 h" value={m.updates_24h.toLocaleString()} note={`${m.markets_seen_24h} markets watched`} />
        <Metric label="Automatic trading" value={<Status status={t.live_enabled ? "bad" : "good"} label={t.live_enabled ? "LIVE money on" : "paper only"} />} note={t.stop_file ? "STOP file present: no live orders" : `caps $${t.caps?.per_order ?? 5}/order, $${t.caps?.per_day ?? 25}/day, $${t.caps?.total_open ?? 250} total`} icon={<ShieldCheck size={14} />} />
      </div>
      <div className="grid cols-2">
        <Card title="Changes recorded per hour" sub="UTC, last 24 hours; only moves are saved">
          {m.updates_by_hour.length ? <Bars items={m.updates_by_hour.map((h) => ({ label: h.hour.slice(11, 13), value: h.n }))} format={(v) => String(Math.round(v))} ariaLabel="Recorded changes per hour" /> : <Empty>No changes yet.</Empty>}
        </Card>
        <Card title="Unusual moves" sub="mid price moved 10+ cents within 5 minutes" icon={<TriangleAlert size={16} />} flush>
          <Table rows={m.alerts} rowKey={(a) => a.t + a.ticker} empty="No unusual move recorded." cols={[
            { key: "t", label: "Market", primary: true, render: (a) => <><div className="cell-main">{a.ticker}</div><div className="cell-sub">{a.series} · {dateTime(a.t)}</div></> },
            { key: "m", label: "Move", num: true, render: (a) => `${pct(a.from_mid, 0)} → ${pct(a.mid, 0)}` },
            { key: "k", label: "What", render: (a) => <span className="small">{a.kind}</span> },
          ]} />
        </Card>
      </div>
      <Card title="Biggest moves, last 24 hours" sub="change in the market's implied probability (mid price)" flush>
        <Table rows={m.movers_24h} rowKey={(x) => x.ticker} empty="No market moved 2 cents or more." cols={[
          { key: "t", label: "Market", primary: true, render: (x) => <><div className="cell-main">{x.ticker}</div><div className="cell-sub">{x.series} · closes {dateTime(x.close)}</div></> },
          { key: "f", label: "24 h ago", num: true, render: (x) => pct(x.from_mid, 0) },
          { key: "n", label: "Now", num: true, render: (x) => pct(x.mid, 0) },
          { key: "c", label: "Change", num: true, sort: (x) => Math.abs(x.change), render: (x) => signedCents(x.change) },
          { key: "v", label: "Volume 24 h", num: true, render: (x) => x.volume_24h ? Number(x.volume_24h).toLocaleString() : "—" },
        ]} />
      </Card>
      <div className="grid cols-2">
        <Card title="Automatic trading" sub="each frozen research candidate trades its own $250 paper account; real money stays off unless you switch it on" icon={<Bot size={16} />} flush>
          {t.error ? <Empty>{t.error}</Empty> : (
            <Table rows={t.strategies ?? []} rowKey={(s) => s.mode + s.strategy} empty="No trade yet. Candidates trade only about 1 h or 24 h before a market closes, when their edge beats the price by 3+ cents after fees." cols={[
              { key: "s", label: "Strategy", primary: true, render: (s) => <><div className="cell-main">{s.strategy}</div><div className="cell-sub">{s.mode}</div></> },
              { key: "f", label: "Trades", num: true, render: (s) => `${s.filled} (${s.refused} refused)` },
              { key: "o", label: "Open risk", num: true, render: (s) => `$${num(s.open_risk, 2)}` },
              { key: "p", label: "Settled P&L", num: true, render: (s) => s.settled ? `$${num(s.pnl, 2)} (${s.wins}/${s.settled} won)` : "—" },
            ]} />
          )}
        </Card>
        <Card title="Research engine" sub={m.research?.last_cycle ? `last cycle ${dateTime(m.research.at ?? null)}; next ${dateTime(m.research.next_run ?? null)}` : ""}>
          <div className="stack-sm small">
            <div><b>Being confirmed on new data:</b> {m.research?.candidates?.length ? m.research.candidates.map((c) => c.id).join(", ") : "nothing yet"}</div>
            <div><b>Mistakes on record:</b> {m.research?.mistakes_total ?? 0}</div>
            {(m.research?.learned ?? []).slice(-4).map((l) => <div key={l} className="muted">• {l}</div>)}
          </div>
        </Card>
      </div>
      {m.frequency_experiment && (
        <Card title="Does watching more often help?" sub={`historical 1-minute data: ${m.frequency_experiment.rows} forecasts, ${m.frequency_experiment.events} releases; paired test by release`} flush>
          <Table rows={m.frequency_experiment.comparisons} rowKey={(c) => c.faster + c.slower} cols={[
            { key: "a", label: "Comparison", primary: true, render: (c) => `${c.faster} vs ${c.slower}` },
            { key: "d", label: "Brier change", num: true, render: (c) => num(c.brier_diff, 4) },
            { key: "ci", label: "95% interval", num: true, render: (c) => `${num(c.ci[0], 4)} to ${num(c.ci[1], 4)}` },
            { key: "v", label: "Verdict", render: (c) => <Status status={c.holm_significant ? "good" : "none"} label={c.holm_significant ? "better" : "no reliable difference"} /> },
          ]} />
        </Card>
      )}
      <div className="grid cols-2">
        <Card title="Markets closing in the next 48 hours" sub="latest recorded quotes" flush>
          <Table rows={m.closing_48h} rowKey={(c) => c.ticker} empty="Nothing tracked closes in the next 48 hours." cols={[
            { key: "t", label: "Market", primary: true, render: (c) => <><div className="cell-main">{c.ticker}</div><div className="cell-sub">closes {dateTime(c.close)}</div></> },
            { key: "m", label: "Mid", num: true, render: (c) => pct(c.mid, 0) },
            { key: "u", label: "Updated", render: (c) => ago(c.updated) },
          ]} />
        </Card>
        <Card title="Gaps in collection" sub="every interruption over 3 minutes (sleep, network, restarts)" flush>
          <Table rows={r.gaps} rowKey={(g) => g.from} empty="No gap so far." cols={[
            { key: "f", label: "From", primary: true, render: (g) => dateTime(g.from) },
            { key: "l", label: "Length", num: true, render: (g) => g.seconds >= 3600 ? `${num(g.seconds / 3600, 1)} h` : `${Math.round(g.seconds / 60)} min` },
          ]} />
          {(r.last_error || r.trader_error) && <div className="small muted" style={{ padding: "8px 14px" }}>{r.last_error && <>Last error: {r.last_error}. </>}{r.trader_error && <>Trader: {r.trader_error}</>}</div>}
        </Card>
      </div>
    </div>
  );
}
