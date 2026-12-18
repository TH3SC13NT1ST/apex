import { Card } from "../components/ui";

const IDEAS = [
  {
    title: "Cross-sectional stock momentum",
    status: "not started",
    test: "Rank large US stocks by 12-1 month return, hold the top decile monthly. Needs survivorship-free constituent history (delisted stocks included), or the backtest will look far better than reality.",
    gate: "Reproduce the published long-short spread within its confidence band before trusting any variant.",
  },
  {
    title: "Crypto time-series trend",
    status: "not started",
    test: "Apply the same 12-month (and shorter) trend rule as the ETF strategy to BTC and ETH, with realistic exchange fees and funding costs.",
    gate: "Short history (about 10 years) means wide intervals: treat any result as exploratory, and count every lookback tried as a trial.",
  },
  {
    title: "Weather and other high-count Kalshi series",
    status: "not started",
    test: "Series that settle daily give hundreds of independent outcomes a year, far more than monthly CPI. The same calibration and model-vs-market tests apply.",
    gate: "Needs the daily recorder extended to those series first; then a written hypothesis before looking at results.",
  },
];

export function FuturePage() {
  return (
    <div className="stack">
      <div className="topbar">
        <div>
          <h1>Stocks & crypto research</h1>
          <div className="sub">Not started yet. This page lists the next hypotheses and what each must clear, so they're written down before any data is looked at. No prices or results are shown because none exist.</div>
        </div>
      </div>
      <div className="grid cols-3">
        {IDEAS.map((i) => (
          <Card key={i.title} title={i.title} right={<span className="badge"><span className="dot" />{i.status}</span>}>
            <p className="small"><b>Test.</b> {i.test}</p>
            <p className="small"><b>Bar to clear.</b> {i.gate}</p>
          </Card>
        ))}
      </div>
      <Card title="Rules every new strategy follows">
        <ul className="small muted" style={{ margin: 0, paddingLeft: 18 }}>
          <li>Write the hypothesis and the test in the research log before running it, and count it as a trial.</li>
          <li>Include costs and slippage from the first run; keep a holdout period unopened until one final test.</li>
          <li>A strategy reaches paper trading only after its backtest is recorded here, win or lose, and real money is out of scope.</li>
        </ul>
      </Card>
    </div>
  );
}
