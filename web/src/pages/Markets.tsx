import { useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, Bitcoin, CalendarClock, ChartCandlestick, Info, Landmark, Percent, Star, TrendingUp, Users } from "lucide-react";
import { Banner, Card, DataTag, Drawer, Empty, Freshness, Metric, PageHead, Seg, Status, Table, Tabs, Verdict, toneOf } from "../components/ui";
import { Bars } from "../components/Charts";
import { TimeChart } from "../components/TimeChart";
import { CATEGORY_LABEL, SERIES_INFO, calendar, countdown, fmtSeries, ymOf, type Category } from "../lib/series";
import { cents, date, dateTime, eventLabel, num, pct, signedPct, signedUsd, usd } from "../lib/format";
import { useNow, useWatchlist } from "../lib/hooks";
import { REGISTRY, STATUS_LABEL } from "../lib/registry";
import { drawdownSeries } from "../lib/stats";
import type { AllData, LadderRow, MarketEvent, Point, Series } from "../lib/types";

type Row = { s: Series; e: MarketEvent; volume: number; spread: number | null; contracts: number };

const TABS = [
  { id: "all", label: "All markets", icon: <ChartCandlestick /> },
  { id: "inflation", label: "Inflation", icon: <Percent /> },
  { id: "employment", label: "Employment", icon: <Users /> },
  { id: "fed", label: "Federal Reserve", icon: <Landmark /> },
  { id: "etf", label: "ETFs", icon: <TrendingUp /> },
  { id: "future", label: "Stocks & crypto", icon: <Bitcoin /> },
  { id: "watchlist", label: "Watchlist", icon: <Star /> },
  { id: "calendar", label: "Calendar", icon: <CalendarClock /> },
];

function rowsOf(data: AllData): Row[] {
  return data.markets.series.flatMap((s) => s.events.map((e) => {
    const spreads = e.ladder.filter((l) => l.bid !== null && l.ask !== null && l.ask > 0).map((l) => (l.ask as number) - (l.bid as number));
    return { s, e, volume: e.ladder.reduce((a, l) => a + (l.volume ?? 0), 0), contracts: e.ladder.length, spread: spreads.length ? spreads.reduce((a, b) => a + b, 0) / spreads.length : null };
  }));
}

export function MarketsPage({ data, tab, arg, query }: { data: AllData; tab: string; arg: string; query: URLSearchParams }) {
  const watch = useWatchlist();
  if (tab === "event") return <EventView key={arg} data={data} ticker={arg} contract={query.get("c")} watch={watch} />;
  const rows = rowsOf(data);
  const active = TABS.some((t) => t.id === tab) ? tab : "all";
  const counts: Record<string, number> = {
    all: rows.length, watchlist: watch.list.length,
    inflation: rows.filter((r) => SERIES_INFO[r.s.series]?.category === "inflation").length,
    employment: rows.filter((r) => SERIES_INFO[r.s.series]?.category === "employment").length,
    fed: rows.filter((r) => SERIES_INFO[r.s.series]?.category === "fed").length,
  };
  return (
    <div className="stack">
      <PageHead
        eyebrow={<><DataTag kind="snapshot" />{active !== "etf" && active !== "future" && <DataTag kind="market" />}</>}
        title={active === "calendar" ? "Economic Calendar" : active === "etf" ? "ETF Trend" : "Market Intelligence"}
        lede={active === "calendar"
          ? "Scheduled releases that have open Kalshi markets, with the last reported value, the market-implied expectation and, for CPI only, the nowcast model."
          : active === "etf"
            ? "Eight asset-class ETFs, each held only while its 12-month return beats cash (SHY). Rebalanced monthly; 10 bp per dollar traded."
            : "Every open market the daily collector records, read-only from Kalshi's public API. Market-implied values are what traders' prices say; model output is labelled separately and exists only for CPI."}
        actions={<Freshness at={active === "etf" ? data.system.last_etf_price_date : data.system.last_successful_collection} label={active === "etf" ? "Latest close" : "Recorded"} staleHours={active === "etf" ? 100 : 30} />}
      />
      <Tabs active={active} items={TABS.map((t) => ({ ...t, href: `#/markets/${t.id === "all" ? "" : t.id}`, count: counts[t.id] }))} />
      {active === "calendar" ? <CalendarView data={data} />
        : active === "etf" ? <EtfView data={data} />
        : active === "future" ? <FutureView />
        : (
          <>
            {active === "inflation" && <NowcastPanel data={data} />}
            {(active === "employment" || active === "fed") && (
              <Banner tone="info"><b>Market prices only.</b> APEX has not built a forecasting model for {active === "fed" ? "Fed decisions" : "payrolls or unemployment"}, so nothing on this tab is an APEX prediction.</Banner>
            )}
            <MarketTable rows={active === "all" ? rows : active === "watchlist" ? rows.filter((r) => watch.has(r.e.event_ticker)) : rows.filter((r) => SERIES_INFO[r.s.series]?.category === (active as Category))}
              data={data} watch={watch} showCat={active === "all" || active === "watchlist"}
              empty={active === "watchlist" ? "Your watchlist is empty. Star an event in any market table to pin it here. It is saved on this device only." : "No open markets in this category."} />
          </>
        )}
    </div>
  );
}

/* ---------------- market table ---------------- */

function MarketTable({ rows, data, watch, empty, showCat }: { rows: Row[]; data: AllData; watch: ReturnType<typeof useWatchlist>; empty: string; showCat: boolean }) {
  const now = useNow(60000);
  const [cat, setCat] = useState<"any" | Category>("any");
  const shown = cat === "any" ? rows : rows.filter((r) => SERIES_INFO[r.s.series]?.category === cat);
  const model = data.markets.cpi_model.latest;
  return (
    <Card flush>
      <Table rows={shown} rowKey={(r) => r.e.event_ticker} onRow={(r) => (window.location.hash = `#/markets/event/${r.e.event_ticker}`)}
        initialSort={{ key: "close", desc: false }} empty={empty}
        search={(r) => `${r.s.series} ${r.e.event_ticker} ${SERIES_INFO[r.s.series]?.label} ${eventLabel(r.e.event_ticker)}`}
        tools={showCat && rows.length > 0 && (
          <Seg label="Category" value={cat} onChange={setCat} options={[{ value: "any", label: "All" }, ...(["inflation", "employment", "fed"] as Category[]).map((c) => ({ value: c, label: CATEGORY_LABEL[c] }))]} />
        )}
        cols={[
          { key: "star", label: "Watch", width: 52, render: (r) => (
            <button className={`star ${watch.has(r.e.event_ticker) ? "on" : ""}`} aria-pressed={watch.has(r.e.event_ticker)} aria-label={`Watch ${r.e.event_ticker}`}
              onClick={(ev) => { ev.stopPropagation(); watch.toggle(r.e.event_ticker); }}><Star /></button>
          ) },
          { key: "series", label: "Market", primary: true, sort: (r) => r.s.series, render: (r) => (
            <><div className="cell-main">{SERIES_INFO[r.s.series]?.label ?? r.s.series}</div><div className="cell-sub mono">{r.e.event_ticker}</div></>
          ) },
          { key: "event", label: "Event", sort: (r) => r.e.event_ticker, render: (r) => eventLabel(r.e.event_ticker) },
          { key: "close", label: "Closes", sort: (r) => r.e.close_time, render: (r) => <><div>{date(r.e.close_time)}</div><div className="cell-sub countdown">{countdown(r.e.close_time, now)}</div></> },
          { key: "implied", label: "Market-implied", num: true, sort: (r) => r.e.implied?.mean, render: (r) => (r.s.series === "KXFEDDECISION" ? <span className="faint">outcomes</span> : fmtSeries(r.s.series, r.e.implied?.mean)) },
          { key: "model", label: "Model", num: true, render: (r) => {
            if (r.s.series !== "KXCPI" && r.s.series !== "KXCPICORE") return <span className="faint" title="No APEX model for this market">none</span>;
            const n = model.find((m) => m.target_month === ymOf(r.e.event_ticker));
            const v = r.s.series === "KXCPI" ? n?.cpi : n?.core_cpi;
            return v === null || v === undefined ? <span className="faint" title="No nowcast recorded for this month">—</span> : <span title="Cleveland Fed nowcast (retired model)">{v.toFixed(2)}%</span>;
          } },
          { key: "last", label: "Last print", num: true, sort: (r) => r.s.released[r.s.released.length - 1]?.[1], render: (r) => fmtSeries(r.s.series, r.s.released[r.s.released.length - 1]?.[1]) },
          { key: "n", label: "Contracts", num: true, sort: (r) => r.contracts, render: (r) => r.contracts },
          { key: "spread", label: "Avg spread", num: true, sort: (r) => r.spread, render: (r) => cents(r.spread) },
          { key: "vol", label: "Volume", num: true, sort: (r) => r.volume, render: (r) => num(r.volume, 0) },
        ]} />
    </Card>
  );
}

/* ---------------- CPI: market vs model ---------------- */

function NowcastPanel({ data }: { data: AllData }) {
  const m = data.markets.cpi_model;
  const latest = m.latest[0];
  const cpi = data.markets.series.find((s) => s.series === "KXCPI");
  const ev = cpi?.events.find((e) => ymOf(e.event_ticker) === latest?.target_month);
  const exp = data.research.experiments.find((e) => e.id === "cpi_nowcast_model");
  return (
    <div className="metric-strip">
      <Metric label={<><DataTag kind="market" text="Market" /> CPI {latest?.target_month ?? ""}</>} value={fmtSeries("KXCPI", ev?.implied?.mean)} note={ev ? `implied by ${ev.ladder.length} ${eventLabel(ev.event_ticker)} brackets` : "no open market for that month"} />
      <Metric label={<><DataTag kind="model" text="Model" /> Cleveland Fed nowcast</>} value={latest?.cpi != null ? `${latest.cpi.toFixed(2)}%` : "—"} note={latest ? `their ${latest.as_of_label} value, recorded ${date(latest.recorded_at)}` : "not recorded yet"} />
      <Metric label="Core CPI nowcast" value={latest?.core_cpi != null ? `${latest.core_cpi.toFixed(2)}%` : "—"} note="month over month" />
      <Metric label="Model status" value={exp ? <Verdict v={exp.verdict} /> : <Status status="bad" label="retired" />}
        note={<>Retired at gate G3 (σ {m.sigma.toFixed(2)} pp). <a href="#/strategies/nowcast-disagreement">Why</a></>} />
    </div>
  );
}

/* ---------------- event view ---------------- */

function EventView({ data, ticker, contract, watch }: { data: AllData; ticker: string; contract: string | null; watch: ReturnType<typeof useWatchlist> }) {
  const now = useNow(30000);
  const s = data.markets.series.find((x) => x.events.some((e) => e.event_ticker === ticker));
  const ev = s?.events.find((e) => e.event_ticker === ticker);
  const [sel, setSel] = useState<string | null>(contract);
  if (!s || !ev) {
    return (
      <div className="stack">
        <a href="#/markets" className="small"><ArrowLeft size={13} /> Market Intelligence</a>
        <Empty boxed title="Event not found">{ticker} isn't among the open markets in the latest snapshot. It may have closed; settled values appear in its series history.</Empty>
      </div>
    );
  }
  const info = SERIES_INFO[s.series];
  const cat = s.series === "KXFEDDECISION";
  const model = s.series === "KXCPI" ? data.markets.cpi_model.prob_above[ymOf(ev.event_ticker)] : undefined;
  const nc = data.markets.cpi_model.latest.find((n) => n.target_month === ymOf(ev.event_ticker));
  const ncVal = s.series === "KXCPI" ? nc?.cpi : s.series === "KXCPICORE" ? nc?.core_cpi : null;
  const trades = data.paper.strategies.flatMap((st) => st.trades.filter((t) => t.event_ticker === ev.event_ticker || t.ticker.startsWith(ev.event_ticker + "-")).map((t) => ({ ...t, strategyName: st.name })));
  const vol = ev.ladder.reduce((a, l) => a + (l.volume ?? 0), 0);
  const selRow = ev.ladder.find((l) => l.ticker === sel);
  const pick = (c: string | null) => {
    setSel(c);
    history.replaceState(null, "", `#/markets/event/${ev.event_ticker}${c ? `?c=${encodeURIComponent(c)}` : ""}`);
  };
  return (
    <div className="stack">
      <a href={`#/markets/${info?.category ?? ""}`} className="small row tight"><ArrowLeft size={13} /> {CATEGORY_LABEL[info?.category ?? "inflation"]} markets</a>
      <PageHead
        eyebrow={<><DataTag kind="snapshot" /><span className="mono">{ev.event_ticker}</span></>}
        title={`${info?.label ?? s.series} · ${eventLabel(ev.event_ticker)}`}
        lede={s.description}
        actions={
          <button className={`btn ${watch.has(ev.event_ticker) ? "" : "ghost"}`} onClick={() => watch.toggle(ev.event_ticker)} aria-pressed={watch.has(ev.event_ticker)}>
            <Star style={watch.has(ev.event_ticker) ? { fill: "var(--warn)", color: "var(--warn)" } : undefined} />{watch.has(ev.event_ticker) ? "Watching" : "Watch"}
          </button>
        }
      />
      <div className="metric-strip">
        <Metric label={<><DataTag kind="market" text="Market" /> implied</>} value={cat ? "see outcomes" : fmtSeries(s.series, ev.implied?.mean)} note={cat ? "categorical market" : "probability-weighted bracket mean"} />
        {(s.series === "KXCPI" || s.series === "KXCPICORE") && (
          <Metric label={<><DataTag kind="model" text="Model" /> nowcast</>} value={ncVal !== null && ncVal !== undefined ? `${ncVal.toFixed(2)}%` : "—"} note="Cleveland Fed (retired model)" />
        )}
        <Metric label="Last reported" value={fmtSeries(s.series, s.released[s.released.length - 1]?.[1])} note={s.released.length ? date(s.released[s.released.length - 1][0]) : "no settled event on file"} />
        <Metric label="Market closes in" value={countdown(ev.close_time, now)} note={dateTime(ev.close_time)} />
        <Metric label="Volume" value={num(vol, 0)} note={`${ev.ladder.length} contracts`} />
      </div>
      <div className="grid cols-2">
        <Card title={cat ? "Outcome prices" : "Market-implied distribution"} right={<DataTag kind="market" />}>
          {cat ? <Bars ariaLabel="Outcome prices" items={ev.ladder.map((r) => ({ label: r.label ?? r.ticker, value: r.mid ?? 0 }))} />
            : ev.implied ? <Bars ariaLabel="Implied distribution" items={ev.implied.buckets.map((b) => ({ label: b.label, value: b.p, note: `value used for the mean: ${fmtSeries(s.series, b.value)}` }))} />
            : <Empty>Not enough brackets to build a distribution.</Empty>}
          <p className="faint" style={{ margin: "6px 0 0" }}>{cat ? "Midpoint of bid and ask for each outcome; they need not add to 100%." : "From the bid/ask midpoints of the 'above X' contracts, forced to fall as X rises. Ignores spreads and fees. This is what the market implies, not an APEX forecast."}</p>
        </Card>
        <Card title="Implied value over time" sub="one point per recorded snapshot">
          {cat ? <Empty>Categorical market: no single implied value. Each outcome's price history is in its contract details below.</Empty> : (
            <TimeChart height={240} format={(v) => fmtSeries(s.series, v)} lines={[{ name: "market-implied", points: ev.implied_mean_history, color: "--series-1", markers: true }]}
              emptyText="Not enough recorded snapshots yet; the line grows by one point each day." />
          )}
        </Card>
      </div>
      {model && (
        <Card title="Market vs model: probability of finishing above each strike" right={<><DataTag kind="market" text="Market" /><DataTag kind="model" text="Model" /></>}>
          <MarketVsModel ladder={ev.ladder} model={model} />
        </Card>
      )}
      <Card title="Contracts" sub="select a row for its price history" flush>
        <Table rows={ev.ladder} rowKey={(r) => r.ticker} onRow={(r) => pick(r.ticker)} selected={sel} initialSort={{ key: "strike", desc: false }} cols={[
          { key: "strike", label: cat ? "Outcome" : "Contract", primary: true, sort: (r) => r.strike, render: (r) => <><div className="cell-main">{r.label}</div><div className="cell-sub mono">{r.ticker}</div></> },
          { key: "bid", label: "Bid", num: true, render: (r) => cents(r.bid) },
          { key: "ask", label: "Ask", num: true, render: (r) => cents(r.ask) },
          { key: "spread", label: "Spread", num: true, sort: (r) => (r.ask !== null && r.bid !== null ? r.ask - r.bid : null), render: (r) => (r.ask !== null && r.bid !== null && r.ask > 0 ? <>{cents(r.ask - r.bid)}<span className="spread-bar" aria-hidden="true"><i style={{ left: `${r.bid * 100}%`, width: `${Math.max(2, (r.ask - r.bid) * 100)}%` }} /></span></> : "—") },
          { key: "mid", label: "Market prob.", num: true, sort: (r) => r.mid, render: (r) => pct(r.mid, 0) },
          ...(model ? [{ key: "model", label: "Model prob.", num: true, render: (r: LadderRow) => (r.strike !== null && model[r.strike.toFixed(1)] !== undefined ? pct(model[r.strike.toFixed(1)], 0) : "—") }] : []),
          { key: "vol", label: "Volume", num: true, sort: (r) => r.volume, render: (r) => num(r.volume, 0) },
          { key: "oi", label: "Open interest", num: true, sort: (r) => r.open_interest, render: (r) => num(r.open_interest, 0) },
        ]} />
      </Card>
      {!cat && (
        <Card title={`Reported values, ${info?.short}`} sub="from settled Kalshi events">
          <TimeChart height={200} format={(v) => fmtSeries(s.series, v)} lines={[{ name: "reported", points: s.released, color: "--series-3", markers: true }]} emptyText="No settled events on file." />
        </Card>
      )}
      <Card title="Paper signals in this event">
        {trades.length === 0 ? (
          <p className="muted small" style={{ margin: 0 }}>
            {s.series === "KXCPI" || s.series === "KXCPICORE"
              ? "No signals yet. The CPI strategies only act on markets that close within 48 hours, so they trade on release mornings."
              : "No strategy trades this series: there is no tested model for it, so APEX shows prices only."}
          </p>
        ) : (
          <div className="stack-sm">
            {trades.map((t) => (
              <a key={t.trade_id} href={`#/paper/trade/${t.trade_id}`} className="panel" style={{ color: "inherit" }}>
                <div className="row small"><b>{t.strategyName}</b> {t.side.toUpperCase()} {t.quantity} × <span className="mono">{t.ticker}</span> at {cents(t.entry_price)} · {dateTime(t.decided_at)}</div>
                <div className="faint" style={{ marginTop: 4 }}>{t.reasoning}</div>
              </a>
            ))}
          </div>
        )}
      </Card>
      <ContractDrawer row={selRow} ev={ev} series={s} model={model} onClose={() => pick(null)} />
    </div>
  );
}

function MarketVsModel({ ladder, model }: { ladder: LadderRow[]; model: Record<string, number> }) {
  const rows = ladder.filter((r) => r.strike !== null && r.mid !== null && model[r.strike!.toFixed(1)] !== undefined)
    .map((r) => ({ k: r.strike!, mkt: r.mid as number, mdl: model[r.strike!.toFixed(1)] }));
  const [hover, setHover] = useState<number | null>(null);
  if (!rows.length) return <Empty>No strikes with both a market price and a model probability.</Empty>;
  const W = 640;
  const H = 220;
  const pad = { l: 36, r: 10, t: 22, b: 30 };
  const x = (i: number) => pad.l + ((i + 0.5) / rows.length) * (W - pad.l - pad.r);
  const y = (p: number) => pad.t + (1 - p) * (H - pad.t - pad.b);
  const line = (f: (r: (typeof rows)[number]) => number) => rows.map((r, i) => `${x(i)},${y(f(r))}`).join(" ");
  const bw = (W - pad.l - pad.r) / rows.length;
  return (
    <div>
      <div className="legend" style={{ marginBottom: 6 }}>
        <span><i style={{ background: "var(--series-1)" }} />Kalshi market price</span>
        <span><i style={{ background: "var(--series-7)" }} />Nowcast model</span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: "block", maxWidth: 760 }} role="img" aria-label="Market and model probabilities by strike">
        {[0, 0.5, 1].map((p) => <g key={p}><line x1={pad.l} x2={W - pad.r} y1={y(p)} y2={y(p)} stroke="var(--grid)" /><text x={pad.l - 6} y={y(p) + 4} fontSize="10" textAnchor="end" fill="var(--text-muted)">{p * 100}%</text></g>)}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} stroke="var(--axis)" strokeDasharray="3 3" />}
        <polyline points={line((r) => r.mkt)} fill="none" stroke="var(--series-1)" strokeWidth="2" />
        <polyline points={line((r) => r.mdl)} fill="none" stroke="var(--series-7)" strokeWidth="2" />
        {rows.map((r, i) => (
          <g key={r.k} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <rect x={x(i) - bw / 2} y={pad.t} width={bw} height={H - pad.t - pad.b} fill="transparent" />
            <circle cx={x(i)} cy={y(r.mkt)} r="3.5" fill="var(--series-1)" stroke="var(--surface-1)" strokeWidth="1.5" />
            <circle cx={x(i)} cy={y(r.mdl)} r="3.5" fill="var(--series-7)" stroke="var(--surface-1)" strokeWidth="1.5" />
            <text x={x(i)} y={H - 10} fontSize="10" textAnchor="middle" fill="var(--text-muted)">{r.k}</text>
          </g>
        ))}
        {hover !== null && (
          <text x={W / 2} y={12} fontSize="12" textAnchor="middle" fill="var(--text-primary)" fontWeight="600">
            Above {rows[hover].k}%: market {pct(rows[hover].mkt, 0)} · model {pct(rows[hover].mdl, 0)}
          </text>
        )}
      </svg>
      <p className="faint" style={{ margin: "4px 0 0" }}>Strike (% m/m) along the bottom. Where the lines differ, history says to trust the market: this model scored worse than Kalshi on development months and is retired.</p>
    </div>
  );
}

function ContractDrawer({ row, ev, series, model, onClose }: { row: LadderRow | undefined; ev: MarketEvent; series: Series; model?: Record<string, number>; onClose: () => void }) {
  const hist = row ? ev.price_history?.[row.ticker] ?? [] : [];
  const pts = (i: 1 | 2) => hist.map((h) => [h[0], h[i]] as [string, number | null]);
  const mid = hist.map((h) => [h[0], h[1] !== null && h[2] !== null ? ((h[1] as number) + (h[2] as number)) / 2 : null] as [string, number | null]);
  const volume = hist.map((h) => [h[0], h[3]] as [string, number | null]);
  return (
    <Drawer open={!!row} onClose={onClose} title={row?.label ?? ""} sub={<span className="mono">{row?.ticker}</span>}>
      {row && (
        <>
          <div className="grid keep-2 cols-2">
            <Metric sm label="Bid / ask" value={`${cents(row.bid)} / ${cents(row.ask)}`} note={row.ask !== null && row.bid !== null ? `spread ${cents(row.ask - row.bid)}` : undefined} />
            <Metric sm label="Market probability" value={pct(row.mid, 1)} note="bid/ask midpoint" />
            <Metric sm label="Volume" value={num(row.volume, 0)} note={`open interest ${num(row.open_interest, 0)}`} />
            <Metric sm label="Last trade" value={cents(row.last)} note={`quote recorded ${dateTime(row.recorded_at)}`} />
          </div>
          {model && row.strike !== null && model[row.strike.toFixed(1)] !== undefined && (
            <Banner tone="info"><b>Model vs market:</b> the retired nowcast model gives {pct(model[row.strike.toFixed(1)], 0)} for this strike; the market's midpoint is {pct(row.mid, 0)}.</Banner>
          )}
          <div>
            <h3>Recorded prices</h3>
            <TimeChart height={220} format={(v) => cents(v)} lines={[
              { name: "Ask", points: pts(2), color: "--series-2" },
              { name: "Mid", points: mid, color: "--series-1" },
              { name: "Bid", points: pts(1), color: "--series-3" },
            ]} emptyText="No recorded history for this contract yet." />
          </div>
          <div>
            <h3>Cumulative volume</h3>
            <TimeChart height={140} format={(v) => num(v, 0)} lines={[{ name: "volume", points: volume, color: "--series-4", markers: true }]} emptyText="No volume history yet." />
            <p className="faint" style={{ marginTop: 6 }}>{hist.length} recorded snapshot{hist.length === 1 ? "" : "s"}. Daily snapshots, not a live feed: moves between recordings aren't captured.</p>
          </div>
          <dl className="kv">
            <dt>Event</dt><dd className="mono">{ev.event_ticker}</dd>
            <dt>Series</dt><dd>{SERIES_INFO[series.series]?.label}</dd>
            <dt>Strike</dt><dd>{row.strike ?? "—"}</dd>
            <dt>Closes</dt><dd>{dateTime(row.close_time)}</dd>
            <dt>Title</dt><dd>{row.title}</dd>
          </dl>
          <p className="faint" style={{ margin: 0 }}>Read-only public data. APEX has no Kalshi account connection and cannot place orders.</p>
        </>
      )}
    </Drawer>
  );
}

/* ---------------- calendar ---------------- */

function CalendarView({ data }: { data: AllData }) {
  const now = useNow(30000);
  const [cat, setCat] = useState<"any" | Category>("any");
  const all = useMemo(() => calendar(data, now), [data, now]);
  const items = cat === "any" ? all : all.filter((c) => c.category === cat);
  const months = [...new Set(items.map((c) => c.at.slice(0, 7)))];
  return (
    <div className="stack">
      <div className="row between">
        <Seg label="Category" value={cat} onChange={setCat} options={[{ value: "any", label: "All" }, ...(["inflation", "employment", "fed"] as Category[]).map((c) => ({ value: c, label: CATEGORY_LABEL[c] }))]} />
        <span className="faint">Times shown are Kalshi close times, just before the scheduled release.</span>
      </div>
      {!items.length && <Empty boxed title="No upcoming releases">No open markets in this category right now.</Empty>}
      {months.map((m) => (
        <Card key={m} title={new Date(m + "-15T12:00:00").toLocaleDateString("en-US", { month: "long", year: "numeric" })} flush>
          {items.filter((c) => c.at.startsWith(m)).map((c) => (
            <div key={c.key} className="cal-row">
              <div className="cal-date"><span className="m">{new Date(c.at).toLocaleDateString("en-US", { weekday: "short" })}</span><span className="d">{new Date(c.at).getDate()}</span></div>
              <div style={{ minWidth: 0 }}>
                <div className="row tight"><span className="cell-main">{c.release}</span><span className="faint">{c.agency} · {c.period}</span></div>
                {c.items.map((i) => (
                  <div key={i.series} className="cal-vals">
                    <a href={`#/markets/event/${i.event}`} style={{ minWidth: 110 }}>{SERIES_INFO[i.series].short}</a>
                    <span>Previous <b>{i.series === "KXFEDDECISION" ? "—" : fmtSeries(i.series, i.previous)}</b></span>
                    <span><DataTag kind="market" text="Market" /> <b>{i.series === "KXFEDDECISION" ? "see outcomes" : fmtSeries(i.series, i.implied)}</b></span>
                    {i.model !== null && <span><DataTag kind="model" text="Model" /> <b>{i.model.toFixed(2)}%</b></span>}
                  </div>
                ))}
              </div>
              <div style={{ textAlign: "right" }}>
                <div className="countdown">{countdown(c.at, now)}</div>
                <div className="faint">{new Date(c.at).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZoneName: "short" })}</div>
              </div>
            </div>
          ))}
        </Card>
      ))}
      <p className="faint row tight" style={{ alignItems: "flex-start" }}><Info size={13} style={{ marginTop: 2 }} />
        <span>Release dates come from open Kalshi events, so a release without a listed market won't appear. "Previous" is the value the last settled event resolved to. Forecasts are market-implied; the only model forecast is the retired Cleveland Fed nowcast for CPI.</span></p>
    </div>
  );
}

/* ---------------- ETFs ---------------- */

const ETF_NAMES = ["trend 12m", "equal-weight hold", "60/40 SPY/IEF", "SPY only"];
const ETF_COLORS = ["--series-3", "--series-2", "--series-1", "--bench"];

function EtfView({ data }: { data: AllData }) {
  const etf = data.backtest.etf;
  const T = etf.dates.length;
  const lastMonth = etf.dates[T - 1];
  const ret12 = (s: string) => etf.prices[s][T - 1] / etf.prices[s][T - 13] - 1;
  const cashRet = ret12(etf.cash);
  const signals = etf.universe.map((s) => ({ s, label: etf.labels[s], r: ret12(s), on: ret12(s) > cashRet }));
  const on = signals.filter((x) => x.on).length;
  const exp = data.research.experiments.find((e) => e.id === "etf_trend_12m");
  const strat = data.paper.strategies.find((s) => s.id === "etf_trend_12m_v1");
  const open = strat?.trades.filter((t) => !t.exit_at) ?? [];
  const curves = exp?.curves ?? {};
  return (
    <div className="stack">
      <div className="metric-strip">
        <Metric label={`Signal at ${date(lastMonth)}`} value={`${on} of ${etf.universe.length} on`} note={`${pct(1 - on / etf.universe.length, 1)} in SHY (cash)`} />
        <Metric label={<><DataTag kind="forward" text="Paper" /> portfolio</>} value={usd(strat?.metrics.equity)} tone={toneOf(strat?.metrics.total_return)} note={`${signedPct(strat?.metrics.total_return, 2)} since ${date(strat?.trades[0]?.decided_at)}`} />
        <Metric label={<><DataTag kind="backtest" text="Backtest" /> Sharpe</>} value={exp ? num(exp.metrics.table["trend 12m"].Sharpe) : "—"} note={exp ? `SPY ${num(exp.metrics.table["SPY only"].Sharpe)}; difference not significant` : ""} />
        <Metric label={<><DataTag kind="backtest" text="Backtest" /> max drawdown</>} value={exp ? pct(exp.metrics.table["trend 12m"].maxDD) : "—"} tone="neg" note={exp ? `SPY ${pct(exp.metrics.table["SPY only"].maxDD)}` : ""} />
        <Metric label="Verdict" value={exp ? <Verdict v={exp.verdict} /> : "—"} note={<a href="#/strategies/etf-trend-12m">Strategy page</a>} />
      </div>
      <div className="grid cols-2">
        <Card title="Current signals" sub={`12-month total return to ${date(lastMonth)}`} flush>
          <Table rows={signals} rowKey={(x) => x.s} initialSort={{ key: "r", desc: true }} cols={[
            { key: "s", label: "ETF", primary: true, render: (x) => <><div className="cell-main">{x.s}</div><div className="cell-sub">{x.label}</div></> },
            { key: "r", label: "12m return", num: true, sort: (x) => x.r, render: (x) => <span className={toneOf(x.r) ?? ""}>{signedPct(x.r)}</span> },
            { key: "vs", label: "vs cash", num: true, sort: (x) => x.r - cashRet, render: (x) => signedPct(x.r - cashRet) },
            { key: "on", label: "Signal", render: (x) => (x.on ? <Status status="good" label="hold 12.5%" /> : <Status status="none" label="to cash" />) },
          ]} />
          <div className="card-foot">Cash (SHY) returned {signedPct(cashRet)} over the same 12 months. Month-end closes, dividend-adjusted (Yahoo Finance).</div>
        </Card>
        <Card title="Paper holdings" right={<a href="#/paper" className="small">Paper Trading <ArrowRight size={12} /></a>} flush>
          <Table rows={open} rowKey={(t) => String(t.trade_id)} onRow={(t) => (window.location.hash = `#/paper/trade/${t.trade_id}`)} empty="No open positions yet." cols={[
            { key: "t", label: "ETF", primary: true, render: (t) => <b>{t.ticker}</b> },
            { key: "q", label: "Shares", num: true, render: (t) => num(t.quantity, 2) },
            { key: "e", label: "Entry", num: true, render: (t) => usd(t.entry_price) },
            { key: "m", label: "Mark", num: true, render: (t) => usd(t.mark) },
            { key: "v", label: "Value", num: true, render: (t) => usd((t.mark ?? 0) * t.quantity) },
            { key: "u", label: "Unrealized", num: true, render: (t) => <span className={toneOf(t.unrealized_pnl) ?? ""}>{signedUsd(t.unrealized_pnl)}</span> },
          ]} />
          <div className="card-foot">Unrealized P&L includes the 10 bp entry fee, so a position opened today starts slightly negative.</div>
        </Card>
      </div>
      {exp ? (
        <>
          <Card title={`Growth of $1, ${exp.metrics.period[0]} to ${exp.metrics.period[1]}`} right={<><DataTag kind="backtest" /><span className="faint">log scale</span></>}>
            <TimeChart log height={300} format={(v) => `$${v.toFixed(2)}`} lines={ETF_NAMES.filter((n) => curves[n]).map((n, i) => ({ name: n, points: curves[n], color: ETF_COLORS[i], dashed: n === "SPY only" }))} />
          </Card>
          <Card title="Drawdowns" right={<DataTag kind="backtest" />}>
            <TimeChart height={200} format={(v) => pct(v, 1)} lines={["trend 12m", "SPY only"].filter((n) => curves[n]).map((n) => ({ name: n, points: dd(curves[n]), color: n === "SPY only" ? "--bench" : "--series-3", area: true }))} />
            <p className="faint" style={{ margin: "8px 0 0" }}>More views of this backtest (monthly heatmap, rolling Sharpe, regimes, sensitivity, walk-forward) are in the <a href="#/lab/analytics">Backtest Lab</a>.</p>
          </Card>
        </>
      ) : <Empty boxed>The ETF backtest hasn't been run yet.</Empty>}
    </div>
  );
}

function dd(curve: Point[]): Point[] {
  const d = drawdownSeries(curve.map(([, v]) => v));
  return curve.map(([t], i) => [t, d[i]]);
}

/* ---------------- stocks & crypto ---------------- */

function FutureView() {
  const ideas = REGISTRY.filter((r) => r.status === "untested");
  return (
    <div className="stack">
      <Banner tone="info"><b>No data yet.</b> Stocks and crypto aren't collected. These hypotheses are written down before any data is looked at, which is what keeps a later test honest. No prices or results are shown because none exist.</Banner>
      <div className="grid cols-3">
        {ideas.map((i) => (
          <a key={i.id} href={`#/strategies/${i.id}`} className="reg-card">
            <div className="rc-meta"><Status status="none" label={STATUS_LABEL[i.status]} /><span className="tag">{i.market}</span></div>
            <div className="rc-title">{i.name}</div>
            <div className="rc-text">{i.hypothesis}</div>
            <div className="faint">{i.weaknesses[0]}</div>
          </a>
        ))}
      </div>
    </div>
  );
}
