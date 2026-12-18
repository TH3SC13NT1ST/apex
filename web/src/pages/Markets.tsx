import { useState } from "react";
import { Bars } from "../components/Bars";
import { TimeChart } from "../components/TimeChart";
import { Card, Empty, Freshness, Table, Tile } from "../components/ui";
import { cents, date, dateTime, eventLabel, num, pct, signedUsd } from "../lib/format";
import type { AllData, LadderRow, MarketEvent, Series, Trade } from "../lib/types";

type Fmt = { unit: string; digits: number; scale: number; label: string };
const FMT: Record<string, Fmt> = {
  KXCPI: { unit: "%", digits: 2, scale: 1, label: "CPI m/m" },
  KXCPICORE: { unit: "%", digits: 2, scale: 1, label: "Core CPI m/m" },
  KXPAYROLLS: { unit: "k", digits: 0, scale: 0.001, label: "Payrolls" },
  KXU3: { unit: "%", digits: 2, scale: 1, label: "Unemployment" },
  KXFED: { unit: "%", digits: 2, scale: 1, label: "Fed funds upper bound" },
  KXFEDDECISION: { unit: "", digits: 0, scale: 1, label: "Fed decision" },
};
const fmtVal = (s: string, v: number | null | undefined) => {
  const f = FMT[s];
  return v === null || v === undefined ? "—" : `${(v * f.scale).toLocaleString("en-US", { minimumFractionDigits: f.digits, maximumFractionDigits: f.digits })}${f.unit}`;
};

const TABS: Record<string, { title: string; blurb: string; series: string[] }> = {
  cpi: {
    title: "CPI & inflation",
    blurb: "Kalshi's monthly CPI and core CPI brackets, the Cleveland Fed nowcast, and every released print since 2021.",
    series: ["KXCPI", "KXCPICORE"],
  },
  jobs: {
    title: "Jobs & payrolls",
    blurb: "Nonfarm payrolls and the unemployment rate. Market prices only: no independent model has been built for these yet.",
    series: ["KXPAYROLLS", "KXU3"],
  },
  fed: {
    title: "Fed interest rates",
    blurb: "The fed funds rate after each FOMC meeting and the size of each move, as priced on Kalshi. Market prices only: no model yet.",
    series: ["KXFED", "KXFEDDECISION"],
  },
};

export function MarketsPage({ data, tab }: { data: AllData; tab: string }) {
  if (tab === "all") return <AllMarkets data={data} />;
  const t = TABS[tab] ?? TABS.cpi;
  const bySeries = Object.fromEntries(data.markets.series.map((s) => [s.series, s]));
  const trades = data.paper.strategies.flatMap((s) => s.trades.map((tr) => ({ ...tr, strategyName: s.name })));
  return (
    <div className="stack">
      <div className="topbar">
        <div>
          <h1>{t.title}</h1>
          <div className="sub">{t.blurb}</div>
        </div>
        <Freshness at={data.system.last_successful_collection} label="Prices recorded" />
      </div>
      {tab === "cpi" && <NowcastCard data={data} />}
      {t.series.map((s) => bySeries[s] && <SeriesPanel key={s} s={bySeries[s]} data={data} trades={trades.filter((tr) => tr.ticker.startsWith(s + "-"))} />)}
    </div>
  );
}

function NowcastCard({ data }: { data: AllData }) {
  const m = data.markets.cpi_model;
  const latest = m.latest[0];
  const cpi = data.markets.series.find((s) => s.series === "KXCPI");
  const ev = cpi?.events.find((e) => e.event_ticker.endsWith(monthCode(latest?.target_month)));
  return (
    <div className="grid cols-4">
      <Tile label={`Cleveland Fed nowcast, CPI ${latest?.target_month ?? ""}`} value={latest?.cpi != null ? `${latest.cpi.toFixed(2)}%` : "—"} note={latest ? `their ${latest.as_of_label} value, recorded ${date(latest.recorded_at)}` : "not recorded yet"} />
      <Tile label="Core CPI nowcast" value={latest?.core_cpi != null ? `${latest.core_cpi.toFixed(2)}%` : "—"} note="month over month" />
      <Tile label="Kalshi-implied CPI, same month" value={ev?.implied?.mean != null ? `${ev.implied.mean.toFixed(2)}%` : "—"} note={ev ? `from the ${eventLabel(ev.event_ticker)} bracket prices` : "no open market for that month"} />
      <Tile label="Nowcast model status" value="Retired" note={`worse than Kalshi on dev months (σ ${m.sigma.toFixed(2)}); shown for comparison`} />
    </div>
  );
}

function monthCode(ym?: string) {
  if (!ym) return "~";
  const [y, mo] = ym.split("-");
  return `${y.slice(2)}${["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"][Number(mo) - 1]}`;
}

function SeriesPanel({ s, data, trades }: { s: Series; data: AllData; trades: (Trade & { strategyName: string })[] }) {
  const [idx, setIdx] = useState(0);
  const ev: MarketEvent | undefined = s.events[idx];
  const cat = s.series === "KXFEDDECISION";
  const model = s.series === "KXCPI" && ev ? data.markets.cpi_model.prob_above[ymOf(ev.event_ticker)] : undefined;
  const released = s.released;
  return (
    <Card title={`${FMT[s.series].label} · ${s.series}`} right={<span className="faint">{s.events.length} open events · {released.length} settled events on file</span>}>
      {!ev ? <Empty>No open markets in this series right now.</Empty> : (
        <div className="stack">
          <div className="row">
            <label className="field" style={{ minWidth: 200 }}>
              Event
              <select value={idx} onChange={(e) => setIdx(Number(e.target.value))}>
                {s.events.map((e, i) => <option key={e.event_ticker} value={i}>{eventLabel(e.event_ticker)} · closes {date(e.close_time)}</option>)}
              </select>
            </label>
            {ev.implied?.mean != null && <div className="tile" style={{ padding: "8px 12px" }}><div className="tile-label">Market-implied value</div><b>{fmtVal(s.series, ev.implied.mean)}</b></div>}
            <span className="faint">quotes recorded {dateTime(ev.ladder[0]?.recorded_at)}</span>
          </div>
          <div className="grid cols-2">
            <div>
              <h3>{cat ? "Outcome prices" : "Market-implied distribution"}</h3>
              {cat ? (
                <Bars items={ev.ladder.map((r) => ({ label: r.label ?? r.ticker, value: r.mid ?? 0 }))} />
              ) : ev.implied ? (
                <Bars items={ev.implied.buckets.map((b) => ({ label: b.label, value: b.p, note: `value used for the mean: ${fmtVal(s.series, b.value)}` }))} />
              ) : <Empty>Not enough brackets to build a distribution.</Empty>}
              <p className="faint">{cat ? "Mid of bid and ask. These don't have to add to 100%." : "From bid/ask mids of the 'above X' contracts, forced to fall as X rises. Ignores spreads and fees."}</p>
            </div>
            <div>
              <h3>Implied value over time</h3>
              <TimeChart height={220} format={(v) => fmtVal(s.series, v)} lines={[{ name: "implied", points: ev.implied_mean_history, color: "--series-1", markers: true }]}
                emptyText="One point per daily recording; the line grows from Dec 18, 2026." />
            </div>
          </div>
          <Ladder rows={ev.ladder} model={model} cat={cat} />
        </div>
      )}
      {!cat && (
        <div style={{ marginTop: 16 }}>
          <h3>Released values (settled Kalshi events)</h3>
          <TimeChart height={200} format={(v) => fmtVal(s.series, v)} lines={[{ name: "released", points: released, color: "--series-3", markers: true }]} emptyText="No settled events on file." />
        </div>
      )}
      <div style={{ marginTop: 16 }}>
        <h3>Paper signals in this series</h3>
        {trades.length === 0 ? (
          <p className="muted small">
            {s.series === "KXCPI" || s.series === "KXCPICORE"
              ? "No signals yet. The CPI strategies only act on markets that close within 48 hours (the range the history tests covered), so they trade on release mornings."
              : "No strategy trades this series. There is no tested model for it, so the dashboard shows prices only."}
          </p>
        ) : (
          <div className="stack" style={{ gap: 10 }}>
            {trades.map((t) => (
              <div key={t.trade_id}>
                <div className="row small"><b>{t.strategyName}</b> bought {t.quantity} {t.side.toUpperCase()} <span className="mono">{t.ticker}</span> at {cents(t.entry_price)} · {dateTime(t.decided_at)}
                  {t.realized_pnl !== undefined && <span className={t.realized_pnl >= 0 ? "up" : "down"}>{signedUsd(t.realized_pnl)}</span>}</div>
                <div className="reason">{t.reasoning}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </Card>
  );
}

function ymOf(ev: string) {
  const code = ev.split("-")[1];
  const mon = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"].indexOf(code.slice(2)) + 1;
  return `20${code.slice(0, 2)}-${String(mon).padStart(2, "0")}`;
}

function Ladder({ rows, model, cat }: { rows: LadderRow[]; model?: Record<string, number>; cat: boolean }) {
  return (
    <Table
      rows={rows}
      rowKey={(r) => r.ticker}
      cols={[
        { key: "label", label: cat ? "Outcome" : "Contract", render: (r) => <><div>{r.label}</div><div className="faint mono">{r.ticker}</div></> },
        { key: "bid", label: "Bid", num: true, render: (r) => cents(r.bid) },
        { key: "ask", label: "Ask", num: true, render: (r) => cents(r.ask) },
        { key: "mid", label: "Mid (market prob.)", num: true, render: (r) => pct(r.mid, 0), sort: (r) => r.mid },
        ...(model ? [{ key: "model", label: "Nowcast model", num: true, render: (r: LadderRow) => (r.strike !== null && model[r.strike.toFixed(1)] !== undefined ? pct(model[r.strike.toFixed(1)], 0) : "—") }] : []),
        { key: "vol", label: "Volume", num: true, render: (r) => num(r.volume, 0), sort: (r) => r.volume },
        { key: "oi", label: "Open interest", num: true, render: (r) => num(r.open_interest, 0), sort: (r) => r.open_interest },
      ]}
    />
  );
}

function AllMarkets({ data }: { data: AllData }) {
  const rows = data.markets.series.flatMap((s) => s.events.map((e) => ({ s, e })));
  return (
    <div className="stack">
      <div className="topbar">
        <div>
          <h1>All Kalshi markets</h1>
          <div className="sub">Every open event the daily recorder captures. Read-only public data; no account is connected.</div>
        </div>
        <Freshness at={data.system.last_successful_collection} label="Prices recorded" />
      </div>
      <Card>
        <Table
          rows={rows}
          rowKey={(r) => r.e.event_ticker}
          initialSort={{ key: "close", desc: false }}
          onRow={(r) => (window.location.hash = `#/markets/${r.s.series.includes("CPI") ? "cpi" : r.s.series.includes("FED") ? "fed" : "jobs"}`)}
          cols={[
            { key: "series", label: "Series", render: (r) => <><b>{FMT[r.s.series].label}</b><div className="faint mono">{r.s.series}</div></>, sort: (r) => r.s.series },
            { key: "event", label: "Event", render: (r) => eventLabel(r.e.event_ticker), sort: (r) => r.e.event_ticker },
            { key: "close", label: "Closes", render: (r) => date(r.e.close_time), sort: (r) => r.e.close_time },
            { key: "n", label: "Contracts", num: true, render: (r) => r.e.ladder.length },
            { key: "implied", label: "Implied value", num: true, render: (r) => fmtVal(r.s.series, r.e.implied?.mean) },
            { key: "vol", label: "Volume", num: true, render: (r) => num(r.e.ladder.reduce((a, l) => a + (l.volume ?? 0), 0), 0), sort: (r) => r.e.ladder.reduce((a, l) => a + (l.volume ?? 0), 0) },
          ]}
        />
      </Card>
    </div>
  );
}
