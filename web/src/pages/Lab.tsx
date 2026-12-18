import { useMemo, useState } from "react";
import { TimeChart } from "../components/TimeChart";
import { Card, Seg, Table, Tile, Verdict } from "../components/ui";
import { num, pct, signedCents, signedUsd } from "../lib/format";
import { runEtf, runKalshi, type EtfParams, type KalshiParams, type KSummary, type Stats } from "../lib/backtest";
import { verdict } from "../lib/stats";
import type { AllData } from "../lib/types";

const COLORS: Record<string, string> = { trend: "--series-1", "equal-weight hold": "--series-2", "60/40 SPY/IEF": "--series-3", "SPY only": "--series-7" };
const TRIALS_KEY = "apex.lab.trials";

/** Every distinct configuration you run is another trial; the deflated Sharpe ratio counts them. */
function useTrials(base: number) {
  const [seen, setSeen] = useState<string[]>(() => JSON.parse(localStorage.getItem(TRIALS_KEY) ?? "[]"));
  const add = (key: string) => {
    if (seen.includes(key)) return;
    const next = [...seen, key];
    setSeen(next);
    localStorage.setItem(TRIALS_KEY, JSON.stringify(next));
  };
  const reset = () => {
    setSeen([]);
    localStorage.removeItem(TRIALS_KEY);
  };
  return { total: base + seen.length, mine: seen.length, add, reset };
}

export function LabPage({ data }: { data: AllData }) {
  const [tab, setTab] = useState<"etf" | "kalshi">("etf");
  const trials = useTrials(data.research.trial_count);
  return (
    <div className="stack">
      <div className="topbar">
        <div>
          <h1>Backtest lab</h1>
          <div className="sub">Re-run the tested strategies with your own parameters, in your browser, on the same data and code as the research log (checked by parity tests).</div>
        </div>
        <Seg value={tab} onChange={setTab} options={[{ value: "etf", label: "ETF trend" }, { value: "kalshi", label: "Kalshi CPI rules" }]} />
      </div>
      <div className="banner warn small">
        <div>
          <b>Overfitting warning.</b> Trying many settings and keeping the best one is how backtests lie. You have run {trials.mine} distinct configuration{trials.mine === 1 ? "" : "s"} here,
          so the deflated Sharpe ratio counts {trials.total} trials in total. Use the out-of-sample split: pick settings on the early period, then judge them only on the later one.{" "}
          <button className="btn" style={{ padding: "1px 8px", marginLeft: 6 }} onClick={trials.reset}>Reset my count</button>
        </div>
      </div>
      {tab === "etf" ? <EtfLab data={data} trials={trials} /> : <KalshiLab data={data} trials={trials} />}
    </div>
  );
}

function EtfLab({ data, trials }: { data: AllData; trials: ReturnType<typeof useTrials> }) {
  const etf = data.backtest.etf;
  const first = etf.dates[0].slice(0, 7);
  const last = etf.dates[etf.dates.length - 1].slice(0, 7);
  const [p, setP] = useState<EtfParams>({ lookback: 12, costBp: 10, slippageBp: 0, universe: etf.universe, start: first, end: last, split: "2017-01" });
  const [run, setRun] = useState<EtfParams>(p);
  const key = JSON.stringify(run);
  const res = useMemo(() => {
    try {
      return { ok: runEtf(etf, run, trials.total) };
    } catch (e) {
      return { err: String((e as Error).message) };
    }
  }, [key, trials.total]); // eslint-disable-line react-hooks/exhaustive-deps

  const go = () => {
    setRun(p);
    trials.add("etf:" + JSON.stringify(p));
  };
  const r = res.ok;
  const t = r?.strategies["trend"];
  const ci = r?.sharpeDiffCi["SPY only"];
  return (
    <>
      <Card title="Parameters">
        <div className="form-grid">
          <label className="field">Lookback (months)<input type="number" min={1} max={36} value={p.lookback} onChange={(e) => setP({ ...p, lookback: clamp(+e.target.value, 1, 36) })} /></label>
          <label className="field">Trading cost (bp per $)<input type="number" min={0} max={200} value={p.costBp} onChange={(e) => setP({ ...p, costBp: clamp(+e.target.value, 0, 200) })} /></label>
          <label className="field">Extra slippage (bp per $)<input type="number" min={0} max={200} value={p.slippageBp} onChange={(e) => setP({ ...p, slippageBp: clamp(+e.target.value, 0, 200) })} /></label>
          <label className="field">From<input type="month" min={first} max={last} value={p.start === "0000-00" ? first : p.start} onChange={(e) => setP({ ...p, start: e.target.value || first })} /></label>
          <label className="field">To<input type="month" min={first} max={last} value={p.end} onChange={(e) => setP({ ...p, end: e.target.value || last })} /></label>
          <label className="field">Out-of-sample from<input type="month" min={first} max={last} value={p.split ?? ""} onChange={(e) => setP({ ...p, split: e.target.value || null })} /></label>
        </div>
        <div className="row" style={{ marginTop: 12 }}>
          <span className="small muted">Universe:</span>
          {etf.universe.map((s) => (
            <label key={s} className="check" title={etf.labels[s]}>
              <input type="checkbox" checked={p.universe.includes(s)} onChange={(e) => setP({ ...p, universe: e.target.checked ? [...p.universe, s] : p.universe.filter((x) => x !== s) })} />
              {s}
            </label>
          ))}
          <span className="spacer" />
          <button className="btn" onClick={() => setP({ lookback: 12, costBp: 10, slippageBp: 0, universe: etf.universe, start: first, end: last, split: "2017-01" })}>Research defaults</button>
          <button className="btn primary" onClick={go}>Run backtest</button>
        </div>
        <p className="faint" style={{ marginTop: 8 }}>Monthly rebalance; weights chosen with data to month t earn month t+1. Cash = SHY. Benchmarks use the same costs. Prices: Yahoo, dividend-adjusted.</p>
      </Card>
      {res.err && <div className="banner bad">{res.err}</div>}
      {r && t && ci && (
        <>
          <div className="grid cols-4">
            <Tile label="Trend CAGR" value={pct(t.stats.CAGR)} note={`SPY ${pct(r.strategies["SPY only"].stats.CAGR)} · ${r.dates.length} months`} />
            <Tile label="Trend Sharpe" value={num(t.stats.Sharpe)} note={`SPY ${num(r.strategies["SPY only"].stats.Sharpe)}`} />
            <Tile label="Max drawdown" value={pct(t.stats.maxDD)} tone="down" note={`SPY ${pct(r.strategies["SPY only"].stats.maxDD)}`} />
            <Tile label="Deflated Sharpe" value={pct(r.deflated.dsr, 0)} note={`chance it beats luck after ${r.deflated.trials} trials`} />
          </div>
          <Card title="Is the Sharpe difference real?" right={<Verdict v={verdict(ci[0], ci[1])} />}>
            <p className="small">Block-bootstrap 95% interval of Sharpe(trend) − Sharpe(benchmark), resampling 12-month blocks:</p>
            <div className="row small">
              {Object.entries(r.sharpeDiffCi).map(([k, v]) => <span key={k} className="badge">{k}: [{num(v[0])}, {num(v[1])}]</span>)}
            </div>
            <p className="faint" style={{ marginTop: 8 }}>Average cash weight: {pct(r.avgCash, 0)}. An interval that includes zero means this sample can't tell the strategies apart.</p>
          </Card>
          <Card title="Growth of $1" right={<span className="faint">log scale</span>}>
            <TimeChart log height={300} format={(v) => `$${v.toFixed(2)}`} lines={Object.entries(r.strategies).map(([n, s]) => ({ name: n, color: COLORS[n], points: s.wealth.map((v, i) => [r.dates[i], v] as [string, number]) }))} />
          </Card>
          <Card title="Drawdowns">
            <TimeChart height={200} format={(v) => pct(v, 1)} lines={["trend", "SPY only"].map((n) => ({ name: n, color: COLORS[n], area: true, points: r.strategies[n].drawdown.map((v, i) => [r.dates[i], v] as [string, number]) }))} />
          </Card>
          <Card title="Statistics">
            <StatsTable rows={Object.entries(r.strategies).map(([n, s]) => ({ name: n, all: s.stats, is: s.is, oos: s.oos }))} split={run.split} />
          </Card>
        </>
      )}
    </>
  );
}

function StatsTable({ rows, split }: { rows: { name: string; all: Stats; is?: Stats; oos?: Stats }[]; split: string | null }) {
  const hasSplit = rows.some((r) => r.oos);
  return (
    <>
      <Table rows={rows} rowKey={(r) => r.name} cols={[
        { key: "n", label: "Strategy", render: (r) => <b>{r.name}</b> },
        { key: "c", label: "CAGR", num: true, render: (r) => pct(r.all.CAGR) },
        { key: "v", label: "Volatility", num: true, render: (r) => pct(r.all.vol) },
        { key: "s", label: "Sharpe", num: true, render: (r) => num(r.all.Sharpe) },
        { key: "d", label: "Max DD", num: true, render: (r) => pct(r.all.maxDD) },
        { key: "w", label: "Worst month", num: true, render: (r) => pct(r.all.worst_month) },
        ...(hasSplit ? [
          { key: "is", label: "Sharpe in-sample", num: true, render: (r: { is?: Stats }) => num(r.is?.Sharpe) },
          { key: "oos", label: `Sharpe from ${split}`, num: true, render: (r: { oos?: Stats }) => num(r.oos?.Sharpe) },
        ] : []),
      ]} />
      {!hasSplit && split && <p className="faint">The split needs at least 12 months on each side to be shown.</p>}
    </>
  );
}

function KalshiLab({ data, trials }: { data: AllData; trials: ReturnType<typeof useTrials> }) {
  const rows = data.backtest.kalshi;
  const [p, setP] = useState<KalshiParams>({ rule: "fade", horizon: 24, bandLo: 0.05, bandHi: 0.2, model: "avg12", margin: 0.05, split: "2024-01-01" });
  const [run, setRun] = useState<KalshiParams>(p);
  const res = useMemo(() => runKalshi(rows, run), [JSON.stringify(run)]); // eslint-disable-line react-hooks/exhaustive-deps
  const go = () => {
    setRun(p);
    trials.add("kalshi:" + JSON.stringify(p));
  };
  const a = res.all;
  return (
    <>
      <Card title="Parameters">
        <div className="form-grid">
          <label className="field">Rule
            <select value={p.rule} onChange={(e) => setP({ ...p, rule: e.target.value as KalshiParams["rule"] })}>
              <option value="fade">Fade longshots (buy NO)</option>
              <option value="model">Trade a model's disagreements</option>
            </select>
          </label>
          <label className="field">Price taken
            <select value={p.horizon} onChange={(e) => setP({ ...p, horizon: Number(e.target.value) as 1 | 24 })}>
              <option value={24}>24 hours before close</option>
              <option value={1}>1 hour before close</option>
            </select>
          </label>
          {p.rule === "fade" ? (
            <>
              <label className="field">YES price from (¢)<input type="number" min={1} max={99} value={Math.round(p.bandLo * 100)} onChange={(e) => setP({ ...p, bandLo: clamp(+e.target.value, 1, 99) / 100 })} /></label>
              <label className="field">YES price to (¢)<input type="number" min={1} max={99} value={Math.round(p.bandHi * 100)} onChange={(e) => setP({ ...p, bandHi: clamp(+e.target.value, 1, 99) / 100 })} /></label>
            </>
          ) : (
            <>
              <label className="field">Model
                <select value={p.model} onChange={(e) => setP({ ...p, model: e.target.value as KalshiParams["model"] })}>
                  <option value="avg12">12-month average CPI</option>
                  <option value="last">Last month's CPI</option>
                  <option value="nowcast">Cleveland Fed nowcast</option>
                </select>
              </label>
              <label className="field">Required edge after fees (¢)<input type="number" min={0} max={50} value={Math.round(p.margin * 100)} onChange={(e) => setP({ ...p, margin: clamp(+e.target.value, 0, 50) / 100 })} /></label>
            </>
          )}
          <label className="field">Out-of-sample from<input type="date" value={p.split ?? ""} onChange={(e) => setP({ ...p, split: e.target.value || null })} /></label>
        </div>
        <div className="row" style={{ marginTop: 12 }}>
          <span className="faint">{rows.length} contract snapshots from CPI events that closed before {data.backtest.kalshi_holdout_start}. The holdout months are not included, so they stay untouched.</span>
          <span className="spacer" />
          <button className="btn primary" onClick={go}>Run test</button>
        </div>
      </Card>
      {a.n === 0 ? (
        <div className="empty">No trades under these settings.</div>
      ) : (
        <>
          <div className="grid cols-4">
            <Tile label="Trades" value={a.n} note={`across ${(a as any).months} monthly events`} />
            <Tile label="Win rate" value={pct((a as any).winRate, 0)} note="a high win rate is not an edge" />
            <Tile label="Average per contract" value={signedCents((a as any).avgPnl)} tone={(a as any).avgPnl >= 0 ? "up" : "down"} note={`95% CI ${signedCents((a as any).ci[0])} to ${signedCents((a as any).ci[1])}`} />
            <Tile label="Total (1 contract each)" value={signedUsd((a as any).total)} tone={(a as any).total >= 0 ? "up" : "down"} note="after Kalshi taker fees" />
          </div>
          <Card title="Verdict" right={<Verdict v={verdict((a as any).ci[0], (a as any).ci[1])} />}>
            <SplitRows all={a} is={res.is} oos={res.oos} split={run.split} />
            <p className="faint" style={{ marginTop: 8 }}>Intervals resample whole months. Fills assume one contract was available at the quoted price, so real results would be a little worse.</p>
          </Card>
          <Card title="Cumulative P&L (one contract per trade)">
            <TimeChart height={240} format={(v) => signedUsd(v)} lines={[{ name: "cumulative P&L", color: "--series-1", points: res.curve }]} />
          </Card>
        </>
      )}
    </>
  );
}

function SplitRows({ all, is, oos, split }: { all: KSummary; is?: KSummary; oos?: KSummary; split: string | null }) {
  const rows = [{ k: "All months", s: all }, ...(is ? [{ k: `Before ${split}`, s: is }] : []), ...(oos ? [{ k: `From ${split}`, s: oos }] : [])];
  return (
    <Table rows={rows} rowKey={(r) => r.k} cols={[
      { key: "k", label: "Period", render: (r) => r.k },
      { key: "n", label: "Trades", num: true, render: (r) => r.s.n },
      { key: "w", label: "Win rate", num: true, render: (r) => (r.s.n ? pct((r.s as any).winRate, 0) : "—") },
      { key: "a", label: "Avg / contract", num: true, render: (r) => (r.s.n ? signedCents((r.s as any).avgPnl) : "—") },
      { key: "c", label: "95% CI", num: true, render: (r) => (r.s.n ? `${signedCents((r.s as any).ci[0])} to ${signedCents((r.s as any).ci[1])}` : "—") },
      { key: "v", label: "Verdict", render: (r) => (r.s.n ? <Verdict v={verdict((r.s as any).ci[0], (r.s as any).ci[1])} /> : "—") },
    ]} />
  );
}

function clamp(v: number, lo: number, hi: number) {
  return Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : lo;
}
