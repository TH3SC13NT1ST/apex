import { useMemo, useState } from "react";
import { FlaskConical, Lock, RotateCcw, Play, TrendingUp, Shuffle, Crosshair } from "lucide-react";
import { TimeChart } from "../components/TimeChart";
import { Banner, Card, DataTag, Empty, Metric, PageHead, Seg, Table, Tabs, Verdict, toneOf } from "../components/ui";
import { CalibrationPlot, DivergingLegend, Heatmap, Histogram, ProbScatter, divColor, seqColor } from "../components/Charts";
import { date, num, pct, signedCents, signedPct, signedUsd, usd } from "../lib/format";
import { runEtf, runKalshi, type EtfParams, type KalshiParams, type KSummary, type Stats } from "../lib/backtest";
import { FORECASTER_LABEL, calibrationBins, correlationMatrix, forecastErrors, monthlyTable, regimes, rolling, sensitivityGrid, walkForward, type Forecaster } from "../lib/analytics";
import { verdict } from "../lib/stats";
import { useStored } from "../lib/hooks";
import type { AllData } from "../lib/types";

type Full = Extract<KSummary, { ci: [number, number] }>;
const COLORS: Record<string, string> = { trend: "--series-3", "equal-weight hold": "--series-2", "60/40 SPY/IEF": "--series-1", "SPY only": "--bench" };
const BENCHES = ["SPY only", "60/40 SPY/IEF", "equal-weight hold"] as const;
type Bench = (typeof BENCHES)[number];

/** Every distinct configuration you run is another trial; the deflated Sharpe ratio counts them. */
function useTrials(base: number) {
  const [seen, setSeen] = useStored<string[]>("apex.lab.trials", []);
  return {
    total: base + seen.length, mine: seen.length,
    add: (key: string) => !seen.includes(key) && setSeen([...seen, key]),
    reset: () => setSeen([]),
  };
}

const TABS = [
  { id: "etf", label: "ETF backtest", icon: <TrendingUp /> },
  { id: "kalshi", label: "Kalshi rules", icon: <FlaskConical /> },
  { id: "robustness", label: "Robustness", icon: <Shuffle /> },
  { id: "forecasts", label: "Forecast diagnostics", icon: <Crosshair /> },
];

export function LabPage({ data, tab }: { data: AllData; tab: string }) {
  const active = tab === "analytics" ? "robustness" : TABS.some((t) => t.id === tab) ? tab : "etf";
  const trials = useTrials(data.research.trial_count);
  return (
    <div className="stack">
      <PageHead
        eyebrow={<DataTag kind="backtest" />}
        title="Backtest Lab"
        lede="Re-run the tested strategies with your own settings, in your browser, on the same data and code as the research log (checked by parity tests against the Python)."
      />
      <Tabs active={active} items={TABS.map((t) => ({ ...t, href: `#/lab/${t.id}` }))} />
      {(active === "etf" || active === "kalshi") && (
        <Banner tone="warn">
          <b>Overfitting warning.</b> Trying many settings and keeping the best is how backtests lie. You have run {trials.mine} distinct configuration{trials.mine === 1 ? "" : "s"} here,
          so the deflated Sharpe ratio counts {trials.total} trials. Choose settings on the early period, then judge them only on the later one.{" "}
          <button className="btn sm ghost" onClick={trials.reset}><RotateCcw />Reset my count</button>
        </Banner>
      )}
      <Splits data={data} kind={active === "etf" || active === "robustness" ? "etf" : "kalshi"} />
      {active === "etf" ? <EtfLab data={data} trials={trials} />
        : active === "kalshi" ? <KalshiLab data={data} trials={trials} />
        : active === "robustness" ? <Robustness data={data} />
        : <Forecasts data={data} />}
    </div>
  );
}

/* ---------------- data splits ---------------- */

function Splits({ data, kind }: { data: AllData; kind: "etf" | "kalshi" }) {
  const etf = data.backtest.etf;
  const fwd = data.paper.strategies.find((s) => s.id === "etf_trend_12m_v1")?.trades[0]?.decided_at;
  const steps = kind === "etf"
    ? [
      { name: "Development", text: `${etf.dates[0].slice(0, 7)} to ${etf.dates[etf.dates.length - 1].slice(0, 7)}, all history used by the research backtest`, cls: "" },
      { name: "Validation", text: "your out-of-sample split below; pick settings before it, judge after it", cls: "" },
      { name: "Holdout", text: "none for ETFs: the full history was seen, which is why forward testing matters", cls: "muted" },
      { name: "Forward", text: fwd ? `paper trading since ${date(fwd)}, never used to choose settings` : "paper trading, not started", cls: "" },
    ]
    : [
      { name: "Development", text: `CPI events that closed before ${data.backtest.kalshi_holdout_start} (${data.backtest.kalshi.length} snapshots)`, cls: "" },
      { name: "Validation", text: "your out-of-sample date below, inside the development months", cls: "" },
      { name: "Holdout", text: `events closing on or after ${data.backtest.kalshi_holdout_start}: locked, not even exported to this page`, cls: "lock" },
      { name: "Forward", text: "live markets recorded daily since 2026-12-17, scored as they settle", cls: "" },
    ];
  return (
    <div className="step-row" aria-label="How the data is split">
      {steps.map((s) => (
        <div key={s.name} className={`step ${s.cls}`}>
          <div className="step-name">{s.cls === "lock" && <Lock size={12} />} {s.name}</div>
          <div className="faint">{s.text}</div>
        </div>
      ))}
    </div>
  );
}

/* ---------------- ETF lab ---------------- */

function EtfLab({ data, trials }: { data: AllData; trials: ReturnType<typeof useTrials> }) {
  const etf = data.backtest.etf;
  const first = etf.dates[0].slice(0, 7);
  const last = etf.dates[etf.dates.length - 1].slice(0, 7);
  const defaults: EtfParams = { lookback: 12, costBp: 10, slippageBp: 0, universe: etf.universe, start: first, end: last, split: "2017-01" };
  const [p, setP] = useState<EtfParams>(defaults);
  const [run, setRun] = useState<EtfParams>(p);
  const [capital, setCapital] = useState(10000);
  const [bench, setBench] = useState<Bench>("SPY only");
  const [win, setWin] = useState(36);
  const key = JSON.stringify(run);
  const res = useMemo(() => {
    try {
      return { ok: runEtf(etf, run, trials.total) };
    } catch (e) {
      return { err: String((e as Error).message) };
    }
  }, [key, trials.total]); // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = JSON.stringify(p) !== key;
  const go = () => {
    setRun(p);
    trials.add("etf:" + JSON.stringify(p));
  };
  const r = res.ok;
  const t = r?.strategies["trend"];
  const b = r?.strategies[bench];
  const ci = r?.sharpeDiffCi[bench];
  const rf = useMemo(() => {
    if (!r) return [];
    const cash = etf.prices[etf.cash];
    return r.dates.map((d) => {
      const i = etf.dates.indexOf(d);
      return cash[i] / cash[i - 1] - 1;
    });
  }, [r]); // eslint-disable-line react-hooks/exhaustive-deps
  const roll = useMemo(() => (r && t && b && r.dates.length > win ? { t: rolling(r.dates, t.returns, rf, win), b: rolling(r.dates, b.returns, rf, win) } : null), [r, t, b, rf, win]);
  const heat = useMemo(() => (r && t ? monthlyTable(r.dates, t.returns) : null), [r, t]);
  const heatMax = heat ? Math.max(0.04, ...heat.cell.flat().filter((v): v is number => v !== null).map(Math.abs)) : 0.05;
  return (
    <>
      <Card title="Parameters" right={<span className="faint">{dirty ? "changed, not run yet" : "results below match these settings"}</span>}>
        <div className="form-grid">
          <label className="field">Lookback (months)<input type="number" min={1} max={36} value={p.lookback} onChange={(e) => setP({ ...p, lookback: clamp(+e.target.value, 1, 36) })} /></label>
          <label className="field">Trading cost (bp per $)<input type="number" min={0} max={200} value={p.costBp} onChange={(e) => setP({ ...p, costBp: clamp(+e.target.value, 0, 200) })} /></label>
          <label className="field">Extra slippage (bp per $)<input type="number" min={0} max={200} value={p.slippageBp} onChange={(e) => setP({ ...p, slippageBp: clamp(+e.target.value, 0, 200) })} /></label>
          <label className="field">From<input type="month" min={first} max={last} value={p.start} onChange={(e) => setP({ ...p, start: e.target.value || first })} /></label>
          <label className="field">To<input type="month" min={first} max={last} value={p.end} onChange={(e) => setP({ ...p, end: e.target.value || last })} /></label>
          <label className="field">Out-of-sample from<input type="month" min={first} max={last} value={p.split ?? ""} onChange={(e) => setP({ ...p, split: e.target.value || null })} /></label>
          <label className="field">Starting capital ($)<input type="number" min={100} step={1000} value={capital} onChange={(e) => setCapital(clamp(+e.target.value, 100, 1e9))} /></label>
          <label className="field">Benchmark
            <select value={bench} onChange={(e) => setBench(e.target.value as Bench)}>{BENCHES.map((x) => <option key={x} value={x}>{x}</option>)}</select>
          </label>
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
          <button className="btn" onClick={() => setP(defaults)}>Research defaults</button>
          <button className="btn primary" onClick={go} disabled={!dirty && !!r}><Play />Run backtest</button>
        </div>
        <p className="faint" style={{ margin: "8px 0 0" }}>Monthly rebalance; weights chosen with data to month t earn month t+1 (no look-ahead). Cash = SHY. Benchmarks pay the same costs. Prices: Yahoo Finance, dividend-adjusted month-end closes. Starting capital and benchmark only change the display, so they don't count as trials.</p>
      </Card>
      {res.err && <Banner tone="bad">{res.err}</Banner>}
      {r && t && b && ci && (
        <>
          <div className="metric-strip">
            <Metric label="Ending value" value={usd(capital * t.wealth[t.wealth.length - 1], 0)} note={`${bench} ${usd(capital * b.wealth[b.wealth.length - 1], 0)}`} />
            <Metric label="CAGR" value={pct(t.stats.CAGR)} note={`${bench} ${pct(b.stats.CAGR)} · ${r.dates.length} months`} />
            <Metric label="Volatility" value={pct(t.stats.vol)} note={`${bench} ${pct(b.stats.vol)}`} />
            <Metric label="Sharpe" value={num(t.stats.Sharpe)} note={`${bench} ${num(b.stats.Sharpe)}`} />
            <Metric label="Max drawdown" value={pct(t.stats.maxDD)} tone="neg" note={`${bench} ${pct(b.stats.maxDD)}`} />
            <Metric label="Deflated Sharpe" value={pct(r.deflated.dsr, 0)} tone={r.deflated.dsr >= 0.95 ? "pos" : null}
              note={`P(true Sharpe beats luck) after ${r.deflated.trials} trials; 95% is the bar`} />
          </div>
          <Card title={`Is the Sharpe difference vs ${bench} real?`} right={<Verdict v={verdict(ci[0], ci[1])} />}>
            <p className="small" style={{ margin: 0 }}>
              Block-bootstrap 95% interval of Sharpe(trend) − Sharpe({bench}), resampling 12-month blocks: <b className="mono">[{num(ci[0])}, {num(ci[1])}]</b>.
              {ci[0] <= 0 && ci[1] >= 0 ? " It includes zero, so this sample can't tell the two apart." : ci[0] > 0 ? " It sits above zero." : " It sits below zero: the benchmark did better."}
            </p>
            <p className="faint" style={{ margin: "6px 0 0" }}>Average cash weight {pct(r.avgCash, 0)}. Other benchmarks: {Object.entries(r.sharpeDiffCi).filter(([k]) => k !== bench).map(([k, v]) => `${k} [${num(v[0])}, ${num(v[1])}]`).join(" · ")}.</p>
          </Card>
          <Card title={`Growth of ${usd(capital, 0)}`} right={<span className="faint">log scale</span>}>
            <TimeChart log height={300} format={(v) => usd(v, 0)} lines={["trend", bench].map((n) => ({ name: n, color: COLORS[n], dashed: n !== "trend", points: r.strategies[n].wealth.map((v, i) => [r.dates[i], v * capital] as [string, number]) }))} />
          </Card>
          <div className="grid cols-2">
            <Card title="Drawdowns">
              <TimeChart height={220} format={(v) => pct(v, 1)} lines={["trend", bench].map((n) => ({ name: n, color: COLORS[n], area: true, points: r.strategies[n].drawdown.map((v, i) => [r.dates[i], v] as [string, number]) }))} />
            </Card>
            <Card title="Distribution of monthly returns" sub="trend strategy">
              <Histogram values={t.returns} bins={30} format={(v) => pct(v, 1)} marker={{ at: 0, label: "0" }} color={COLORS.trend} xLabel="monthly return" />
              <p className="faint" style={{ margin: "6px 0 0" }}>Worst month {pct(t.stats.worst_month)}; {pct(t.returns.filter((x) => x > 0).length / t.returns.length, 0)} of months positive.</p>
            </Card>
          </div>
          <Card title="Rolling performance" right={<Seg label="Window" value={win} onChange={setWin} options={[12, 24, 36, 60].map((w) => ({ value: w, label: `${w}m` }))} />}>
            {roll ? (
              <div className="grid cols-2">
                <div><b className="small">Rolling {win}-month Sharpe</b>
                  <TimeChart height={200} format={(v) => num(v)} baseline={{ value: 0 }} lines={[{ name: "trend", points: roll.t.sharpe, color: COLORS.trend }, { name: bench, points: roll.b.sharpe, color: COLORS[bench], dashed: true }]} />
                </div>
                <div><b className="small">Rolling {win}-month volatility (annualized)</b>
                  <TimeChart height={200} format={(v) => pct(v, 1)} lines={[{ name: "trend", points: roll.t.vol, color: COLORS.trend }, { name: bench, points: roll.b.vol, color: COLORS[bench], dashed: true }]} />
                </div>
              </div>
            ) : <Empty>The date range is shorter than the rolling window.</Empty>}
          </Card>
          {heat && (
            <Card title="Monthly returns" sub="trend strategy, net of costs" right={<DivergingLegend max={heatMax} format={(v) => pct(v, 0)} lo="loss" hi="gain" />}>
              <Heatmap rows={heat.years} cols={[...heat.months, "Year"]} minCol={46} labelWidth={48}
                value={(i, j) => (j === 12 ? heat.yearTotal[i] : heat.cell[i][j])} format={(v) => (v * 100).toFixed(1)}
                scale={(v) => divColor(v, heatMax)} cellTitle={(i, j, v) => `${heat.years[i]} ${j === 12 ? "full year" : heat.months[j]}: ${v === null ? "outside the range" : pct(v, 2)}`} />
              <p className="faint" style={{ margin: "6px 0 0" }}>Percent. The Year column compounds that year's months in the selected range.</p>
            </Card>
          )}
          <Card title="Statistics" flush>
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
        { key: "n", label: "Portfolio", primary: true, render: (r) => <b>{r.name}</b> },
        { key: "c", label: "CAGR", num: true, render: (r) => pct(r.all.CAGR) },
        { key: "v", label: "Volatility", num: true, render: (r) => pct(r.all.vol) },
        { key: "s", label: "Sharpe", num: true, render: (r) => num(r.all.Sharpe) },
        { key: "d", label: "Max DD", num: true, render: (r) => pct(r.all.maxDD) },
        { key: "w", label: "Worst month", num: true, render: (r) => pct(r.all.worst_month) },
        ...(hasSplit ? [
          { key: "is", label: `Sharpe before ${split}`, num: true, render: (r: { is?: Stats }) => num(r.is?.Sharpe) },
          { key: "oos", label: `Sharpe from ${split}`, num: true, render: (r: { oos?: Stats }) => num(r.oos?.Sharpe) },
        ] : []),
      ]} />
      {!hasSplit && split && <div className="card-foot">The out-of-sample split needs at least 12 months on each side to be shown.</div>}
    </>
  );
}

/* ---------------- Kalshi lab ---------------- */

function KalshiLab({ data, trials }: { data: AllData; trials: ReturnType<typeof useTrials> }) {
  const rows = data.backtest.kalshi;
  const defaults: KalshiParams = { rule: "fade", horizon: 24, bandLo: 0.05, bandHi: 0.2, model: "avg12", margin: 0.05, split: "2024-01-01" };
  const [p, setP] = useState<KalshiParams>(defaults);
  const [run, setRun] = useState<KalshiParams>(p);
  const res = useMemo(() => runKalshi(rows, run), [JSON.stringify(run)]); // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = JSON.stringify(p) !== JSON.stringify(run);
  const go = () => {
    setRun(p);
    trials.add("kalshi:" + JSON.stringify(p));
  };
  const a = res.all as Full;
  return (
    <>
      <Card title="Parameters" right={<span className="faint">{dirty ? "changed, not run yet" : "results below match these settings"}</span>}>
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
          <label className="field">Out-of-sample from<input type="date" value={p.split ?? ""} max={data.backtest.kalshi_holdout_start} onChange={(e) => setP({ ...p, split: e.target.value || null })} /></label>
        </div>
        <div className="row" style={{ marginTop: 12 }}>
          <span className="faint">Fills pay the ask (or 1 − bid) plus Kalshi's taker fee, one contract per signal.</span>
          <span className="spacer" />
          <button className="btn" onClick={() => setP(defaults)}>Defaults</button>
          <button className="btn primary" onClick={go} disabled={!dirty}><Play />Run test</button>
        </div>
      </Card>
      {a.n === 0 ? (
        <Empty boxed title="No trades">No contract met these rules in the development months.</Empty>
      ) : (
        <>
          <div className="metric-strip">
            <Metric label="Trades" value={a.n} note={`across ${a.months} monthly events`} />
            <Metric label="Win rate" value={pct(a.winRate, 0)} note="a high win rate is not an edge" />
            <Metric label="Average per contract" value={signedCents(a.avgPnl)} tone={toneOf(a.avgPnl)} note={`95% CI ${signedCents(a.ci[0])} to ${signedCents(a.ci[1])}`} />
            <Metric label="Total (1 contract each)" value={signedUsd(a.total)} tone={toneOf(a.total)} note="after fees and spread" />
          </div>
          <Card title="Verdict" right={<Verdict v={verdict(a.ci[0], a.ci[1])} />} flush>
            <SplitRows all={a} is={res.is} oos={res.oos} split={run.split} />
            <div className="card-foot">Intervals resample whole months, because brackets in one month share the same print. Fills assume one contract was available at the quoted price, so real results would be a little worse.</div>
          </Card>
          <div className="grid cols-2">
            <Card title="Cumulative P&L" sub="one contract per trade">
              <TimeChart height={240} format={(v) => signedUsd(v)} baseline={{ value: 0 }} lines={[{ name: "cumulative P&L", color: "--series-1", points: res.curve }]} />
            </Card>
            <Card title="Distribution of trade P&L" sub="per contract">
              <Histogram values={res.trades.map((t) => t.pnl)} bins={24} format={(v) => signedCents(v)} marker={{ at: 0, label: "0" }} xLabel="P&L per contract" />
              <p className="faint" style={{ margin: "6px 0 0" }}>Many small wins and a few large losses is the classic shape of selling longshots: the average, not the win rate, decides.</p>
            </Card>
          </div>
        </>
      )}
    </>
  );
}

function SplitRows({ all, is, oos, split }: { all: KSummary; is?: KSummary; oos?: KSummary; split: string | null }) {
  const rows = [{ k: "All development months", s: all }, ...(is ? [{ k: `Before ${split}`, s: is }] : []), ...(oos ? [{ k: `From ${split}`, s: oos }] : [])];
  return (
    <Table rows={rows.map((r) => ({ k: r.k, s: r.s as Full }))} rowKey={(r) => r.k} cols={[
      { key: "k", label: "Period", primary: true, render: (r) => r.k },
      { key: "n", label: "Trades", num: true, render: (r) => r.s.n },
      { key: "w", label: "Win rate", num: true, render: (r) => (r.s.n ? pct(r.s.winRate, 0) : "—") },
      { key: "a", label: "Avg / contract", num: true, render: (r) => (r.s.n ? signedCents(r.s.avgPnl) : "—") },
      { key: "c", label: "95% CI", num: true, render: (r) => (r.s.n ? `${signedCents(r.s.ci[0])} to ${signedCents(r.s.ci[1])}` : "—") },
      { key: "v", label: "Verdict", render: (r) => (r.s.n ? <Verdict v={verdict(r.s.ci[0], r.s.ci[1])} /> : "—") },
    ]} />
  );
}

/* ---------------- robustness ---------------- */

const LOOKBACKS = [3, 6, 9, 12, 15, 18, 24];
const COSTS = [0, 10, 25, 50];

function Robustness({ data }: { data: AllData }) {
  const etf = data.backtest.etf;
  const first = etf.dates[0].slice(0, 7);
  const last = etf.dates[etf.dates.length - 1].slice(0, 7);
  const grid = useMemo(() => sensitivityGrid(etf, LOOKBACKS, COSTS, first, last), [etf, first, last]);
  const [train, setTrain] = useState(60);
  const wf = useMemo(() => walkForward(etf, [3, 6, 9, 12, 18, 24], 12, train, 12, 10), [etf, train]);
  const reg = useMemo(() => regimes(etf, 12, 10), [etf]);
  const corr = useMemo(() => correlationMatrix(etf, [...etf.universe, etf.cash], first, last), [etf, first, last]);
  const flat = grid.cells.flat();
  const lo = Math.min(...flat);
  const hi = Math.max(...flat);
  let w1 = 1;
  let w2 = 1;
  const wfCurve = wf.oos.map((r, i) => [wf.dates[i], (w1 *= 1 + r)] as [string, number]);
  const wfFixed = wf.fixed.map((r, i) => [wf.dates[i], (w2 *= 1 + r)] as [string, number]);
  return (
    <>
      <Card title="Parameter sensitivity" sub={`Sharpe ratio of the trend rule by lookback and cost, same ${grid.months} months for every cell`}>
        <Heatmap rows={COSTS.map((c) => `${c} bp`)} cols={LOOKBACKS.map((l) => `${l}m`)} minCol={58} labelWidth={56}
          value={(i, j) => grid.cells[i][j]} format={(v) => v.toFixed(2)} scale={(v) => seqColor(v, lo, hi)}
          cellTitle={(i, j, v) => `Lookback ${LOOKBACKS[j]} months, ${COSTS[i]} bp: Sharpe ${num(v)}${LOOKBACKS[j] === 12 && COSTS[i] === 10 ? " (research setting)" : ""}`} />
        <p className="faint" style={{ margin: "8px 0 0" }}>Rows are trading cost per dollar traded, columns the lookback. The research setting is 12 months at 10 bp. A rule whose Sharpe collapses one cell away from its chosen setting is probably overfit; a smooth surface is reassuring but doesn't prove an edge.</p>
      </Card>
      <Card title="Walk-forward validation" sub="re-pick the lookback every 12 months using only the past, then trade it for the next 12"
        right={<Seg label="Training window" value={train} onChange={setTrain} options={[36, 60, 96].map((t) => ({ value: t, label: `${t / 12}y train` }))} />}>
        <div className="metric-strip" style={{ marginBottom: 12 }}>
          <Metric sm label="Walk-forward Sharpe" value={num(wf.summary.oosSharpe)} note={`${wf.summary.months} out-of-sample months`} />
          <Metric sm label="Fixed 12m Sharpe" value={num(wf.summary.fixedSharpe)} note="same months" />
          <Metric sm label="Avg in-sample Sharpe" value={num(wf.summary.avgTrainSharpe)} note="of the chosen lookback" />
          <Metric sm label="Walk-forward CAGR" value={pct(wf.summary.oosCagr)} note={`fixed ${pct(wf.summary.fixedCagr)}`} />
        </div>
        <TimeChart log height={220} format={(v) => `$${v.toFixed(2)}`} lines={[{ name: "walk-forward (re-picked)", points: wfCurve, color: "--series-4" }, { name: "fixed 12-month", points: wfFixed, color: "--series-3", dashed: true }]} />
        <p className="faint" style={{ margin: "8px 0 0" }}>The gap between in-sample and out-of-sample Sharpe is the price of choosing parameters. If re-picking doesn't beat simply fixing 12 months, tuning adds nothing.</p>
        <details style={{ marginTop: 8 }}>
          <summary className="small">Each step ({wf.steps.length})</summary>
          <Table rows={wf.steps} rowKey={(s) => s.from} pageSize={40} cols={[
            { key: "p", label: "Traded", render: (s) => `${s.from} to ${s.to}` },
            { key: "c", label: "Chosen lookback", num: true, render: (s) => `${s.chosen}m` },
            { key: "tr", label: "Train Sharpe", num: true, render: (s) => num(s.trainSharpe) },
            { key: "te", label: "Test Sharpe", num: true, render: (s) => num(s.testSharpe) },
            { key: "fx", label: "Fixed 12m test", num: true, render: (s) => num(s.fixedTestSharpe) },
          ]} />
        </details>
      </Card>
      <div className="grid cols-2">
        <Card title="Regime analysis" sub="SPY trend and volatility known at the start of each month" flush>
          <Table rows={reg.regimes} rowKey={(x) => x.name} cols={[
            { key: "n", label: "Regime", primary: true, render: (x) => <><div className="cell-main">{x.name}</div><div className="cell-sub">{x.months} months</div></> },
            { key: "t", label: "Trend avg/mo", num: true, render: (x) => <span className={toneOf(x.trendAvg) ?? ""}>{signedPct(x.trendAvg, 2)}</span> },
            { key: "s", label: "SPY avg/mo", num: true, render: (x) => <span className={toneOf(x.spyAvg) ?? ""}>{signedPct(x.spyAvg, 2)}</span> },
            { key: "ts", label: "Trend Sharpe", num: true, render: (x) => num(x.trendSharpe) },
            { key: "ss", label: "SPY Sharpe", num: true, render: (x) => num(x.spySharpe) },
            { key: "h", label: "Beat SPY", num: true, render: (x) => pct(x.hit, 0) },
          ]} />
          <div className="card-foot">High vol means SPY's trailing 12-month volatility is above its median ({pct(reg.medianVol, 1)}). Trend following is meant to help in downtrends and cost a little in calm uptrends; few months per regime make these estimates noisy.</div>
        </Card>
        <Card title="Correlation of monthly returns" sub={`${corr.months} months`} right={<DivergingLegend max={1} format={(v) => (v > 0 ? "+" : "") + v.toFixed(0)} lo="" hi="" />}>
          <Heatmap rows={corr.tickers} cols={corr.tickers} minCol={44} labelWidth={44}
            value={(i, j) => corr.m[i][j]} format={(v) => v.toFixed(2)} scale={(v) => (v === null ? "transparent" : divColor(v, 1))}
            cellTitle={(i, j, v) => `${corr.tickers[i]} vs ${corr.tickers[j]}: ${num(v)}`} />
          <p className="faint" style={{ margin: "6px 0 0" }}>Diversification works only when assets don't move together. Correlations change over time and rise in crashes.</p>
        </Card>
      </div>
    </>
  );
}

/* ---------------- forecast diagnostics ---------------- */

const F_COLOR: Record<Forecaster, string> = { mid: "--series-1", avg12: "--series-4", last: "--series-5", nowcast: "--series-2" };

function Forecasts({ data }: { data: AllData }) {
  const rows = data.backtest.kalshi;
  const [h, setH] = useState<1 | 24>(1);
  const [set, setSet] = useState<"baselines" | "nowcast">("baselines");
  const fs: Forecaster[] = set === "baselines" ? ["mid", "avg12", "last"] : ["mid", "nowcast"];
  const fe = useMemo(() => forecastErrors(rows, h, fs), [rows, h, set]); // eslint-disable-line react-hooks/exhaustive-deps
  const model: Forecaster = set === "baselines" ? "avg12" : "nowcast";
  const scatter = useMemo(() => [
    { name: "settled YES", color: "--pos", points: fe.rows.filter((r) => r.y === 1).map((r) => ({ x: r.mid, y: r[model] as number, label: r.ticker })) },
    { name: "settled NO", color: "--series-7", points: fe.rows.filter((r) => r.y === 0).map((r) => ({ x: r.mid, y: r[model] as number, label: r.ticker })) },
  ], [fe, model]);
  return (
    <>
      <div className="row between">
        <div className="row">
          <Seg label="Horizon" value={h} onChange={setH} options={[{ value: 24, label: "24 h before" }, { value: 1, label: "1 h before" }]} />
          <Seg label="Compare" value={set} onChange={setSet} options={[{ value: "baselines", label: "Market vs simple models" }, { value: "nowcast", label: "Market vs nowcast" }]} />
        </div>
        <span className="faint">Development months only ({fe.rows.length} contracts with every forecast available). The holdout stays locked.</span>
      </div>
      <Card title="Accuracy" flush>
        <Table rows={fe.out} rowKey={(x) => x.f} initialSort={{ key: "b", desc: false }} cols={[
          { key: "f", label: "Forecaster", primary: true, render: (x) => <span className="row nowrap tight"><i style={{ width: 10, height: 10, borderRadius: 3, background: `var(${F_COLOR[x.f]})` }} />{x.label}</span> },
          { key: "k", label: "Type", render: (x) => (x.f === "mid" ? <DataTag kind="market" text="Market" /> : <DataTag kind="model" text="Model" />) },
          { key: "n", label: "Contracts", num: true, render: (x) => x.n },
          { key: "b", label: "Brier score", num: true, sort: (x) => x.brier, render: (x) => num(x.brier, 4) },
          { key: "bi", label: "Bias (forecast − outcome)", num: true, render: (x) => signedPct(x.bias, 1) },
        ]} />
        <div className="card-foot">Brier score: mean squared error of the probability; lower is better. Bias above zero means the forecaster said YES more often than YES happened.</div>
      </Card>
      <div className="grid cols-2">
        <Card title="Calibration curves">
          <CalibrationPlot series={fs.map((f) => ({ name: FORECASTER_LABEL[f], color: F_COLOR[f], points: calibrationBins(fe.rows, f) }))} xLabel="forecast probability" />
          <p className="faint" style={{ margin: "6px 0 0" }}>Ten equal-width bins; dot size shows how many contracts fell in each. On the diagonal means "70% happened 70% of the time".</p>
        </Card>
        <Card title="Market vs model, contract by contract" sub={FORECASTER_LABEL[model]}>
          <ProbScatter groups={scatter} xLabel="Kalshi market price" yLabel={FORECASTER_LABEL[model].replace(" model", "")} />
          <p className="faint" style={{ margin: "6px 0 0" }}>Each dot is a contract; color is how it settled. Dots far from the diagonal are disagreements. Trading them lost money after fees (see Experiments).</p>
        </Card>
      </div>
      <Card title="Error distributions" sub="forecast minus outcome">
        <div className={`grid cols-${fs.length}`}>
          {fe.out.map((x) => (
            <div key={x.f}>
              <b className="small">{x.label}</b>
              <Histogram values={x.errors} bins={20} domain={[-1, 1]} format={(v) => v.toFixed(1)} marker={{ at: 0, label: "0" }} color={F_COLOR[x.f]} height={160} />
            </div>
          ))}
        </div>
        <p className="faint" style={{ margin: "6px 0 0" }}>A good forecaster piles errors near zero. Errors near ±1 are confident misses.</p>
      </Card>
    </>
  );
}

function clamp(v: number, lo: number, hi: number) {
  return Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : lo;
}
