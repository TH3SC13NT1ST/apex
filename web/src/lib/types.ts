// Shapes of the files written by src/export_site.py.

export type Point = [string, number];

export type LadderRow = {
  ticker: string; label: string | null; strike: number | null; bid: number | null; ask: number | null;
  mid: number | null; last: number | null; volume: number | null; open_interest: number | null;
  close_time: string; recorded_at: string; title: string;
};

export type Bucket = { label: string; p: number; value: number };

export type MarketEvent = {
  event_ticker: string; close_time: string; ladder: LadderRow[];
  implied: { buckets: Bucket[]; mean: number | null } | null;
  implied_mean_history: Point[];
  /** ticker -> [recorded_at, yes bid, yes ask, volume] for the last 180 days */
  price_history?: Record<string, [string, number | null, number | null, number | null][]>;
};

export type Series = {
  series: string; description: string; events: MarketEvent[]; released: Point[];
  nearest_price_history: Record<string, [string, number | null][]>;
};

export type NowcastRow = { target_month: string; recorded_at: string; cpi: number | null; core_cpi: number | null; as_of_label?: string };

export type MarketsFile = {
  generated_at: string; series: Series[];
  cpi_model: { sigma: number; latest: NowcastRow[]; history: NowcastRow[]; prob_above: Record<string, Record<string, number>> };
};

export type Trade = {
  trade_id: number; strategy: string; ticker: string; event_ticker: string | null; side: string; quantity: number;
  entry_price: number; entry_fee: number; decided_at: string; logged_at: string; est_prob: number | null;
  reasoning: string; exit_price: number | null; exit_fee: number | null; exit_at: string | null; exit_reason: string | null;
  realized_pnl?: number; mark?: number | null; mark_time?: string | null; unrealized_pnl?: number | null;
};

export type StrategyMetrics = {
  equity: number; start_equity: number; observations: number; total_return: number;
  pnl: { day: number; week: number; month: number; all: number };
  max_drawdown: number; sharpe: number | null; sharpe_note: string | null; closed_trades: number; open_trades: number;
  win_rate: number | null; realized_pnl: number; exposure: number | null;
};

export type Strategy = {
  id: string; name: string; kind: "kalshi" | "etf"; status: string; hypothesis: string; evidence: string;
  metrics: StrategyMetrics; equity_curve: Point[]; trades: Trade[];
};

export type PaperFile = {
  generated_at: string; start_equity: number; strategies: Strategy[];
  risk_limits: { max_position_risk: number; max_event_risk: number; daily_loss_stop: number; weekly_loss_stop: number; max_quote_age_minutes: number };
};

export type Experiment = {
  id: string; title: string; kind: string; verdict: string; family: string; first_run: string; code: string;
  method: string; holdout: string; trial_number?: number; run_at: string; code_version: string;
  metrics: any; curves?: Record<string, Point[]>;
};

export type ResearchFile = {
  generated_at: string; experiments: Experiment[]; trial_count: number;
  runs: { experiment_id: string; run_at: string; code_version: string; verdict: string }[];
};

export type KalshiRow = {
  ticker: string; event: string; close: string; h: number; bid: number; ask: number; mid: number;
  last: number; avg12: number; nowcast: number | null; y: number;
};

export type BacktestInputs = {
  generated_at: string;
  etf: { dates: string[]; cash: string; universe: string[]; labels: Record<string, string>; prices: Record<string, number[]> };
  kalshi: KalshiRow[]; kalshi_holdout_start: string;
};

export type CollectionRun = {
  run_id: string; recorded_at: string; source: string; status: string; counts: Record<string, number>; errors: string[];
};

export type SystemFile = {
  generated_at: string; status: string; last_successful_collection: string | null; hours_since_collection: number | null;
  collection_runs: CollectionRun[];
  pipeline_runs: { run_at: string; status: string; steps: Record<string, { ok: boolean; detail: unknown }> }[];
  missed_days: string[]; row_counts: Record<string, number>; last_etf_price_date: string | null;
  notifications: { id: number; created_at: string; level: string; kind: string; message: string }[];
  schedule?: {
    task: string; time_local: string; timezone: string; nominal_next_run: string; catch_up_if_missed: boolean | null;
    registered: boolean | null; detail: Record<string, string>;
  };
  freshness?: Record<string, { latest: string | null; cadence: string; source: string }>;
  storage?: {
    database_bytes: number; raw: { files: number; bytes: number }; live: { files: number; bytes: number };
    state: { file: string; bytes: number; modified: string }[]; backup: { git_repo: boolean; last_commit: string | null; remote: boolean | null };
  };
};

export type AllData = {
  markets: MarketsFile; paper: PaperFile; research: ResearchFile; backtest: BacktestInputs; system: SystemFile;
  /** Written by the Evolution Engine (src/evolution); absent until its first cycle runs. */
  evolution: import("./evolution").EvolutionFile | null;
};
