// Shape of web/public/data/evolution.json, written by src/evolution/export.py.

export type Selective = { points: { coverage: number; answered: number; accuracy: number; brier: number }[]; aurc: number };
export type RelRow = { bin: number; lo: number; hi: number; n: number; mean_p: number; freq: number };

export type BoardRow = {
  model_id: string; name: string; family: string; complexity: number; seconds: number;
  n: number; events?: number; brier: number | null; log_loss: number | null; accuracy: number | null; ece: number | null;
  reliability?: number; resolution?: number; selective?: Selective; selective_by_uncertainty?: Selective;
  reliability_table?: RelRow[]; monthly?: { month: string; n: number; brier: number }[];
  by_horizon?: Record<string, number>;
  decisions: { trades: number; coverage: number; pnl_per_contract?: number; win_rate?: number; total_pnl?: number; max_drawdown?: number; pnl_ci?: [number, number] };
};

export type Check = { id: string; name: string; status: "ok" | "warn" | "fail" | "skipped"; detail: string; seconds: number };
export type Pattern = { segment: string; n: number; stated_yes: number; realized_yes: number; z: number; p_value: number; misses: number; verdict: string };
export type Idea = { id: string; rank: number; title: string; source: string; rationale: string; impact: number; evidence: number; feasibility: number; score: number; runnable: boolean; status: string; link?: string };
export type ForwardEntry = { model_id: string; frozen_at: string; rows: number; events: number; needed: { events: number; rows: number }; state: string };
export type DataQuality = { source: string; rows: number; hours_since_update: number | null; valid_share: number | null; run_success_share: number | null; checks_passed: number; checks_total: number };

export type ProblemSummary = {
  name: string; series: string; champion: string; data_fingerprint: string;
  dev: { rows: number; events: number; first_month?: string; last_month?: string; yes_rate?: number };
  forward_rows: number; leaderboard: BoardRow[]; patterns: Pattern[]; forward_champion: { n: number; brier?: number };
  dev_results: string[]; forward: ForwardEntry[];
};

export type Fix = { id: string; check: string; status: string; branch: string; compare_url?: string | null; summary?: string; tests?: string; recorded_at: string; issue: string };

export type Latest = {
  id: string; trigger: string; started_at: string; seconds: number; data_fingerprint: string;
  dev: { rows: number; events: number; first_month?: string; last_month?: string; yes_rate?: number };
  forward_rows: number; leaderboard: BoardRow[]; forward_champion: { n: number; brier?: number };
  diagnostics: Check[]; data_quality: DataQuality[]; patterns: Pattern[];
  research: { found: number; new: number; errors: string[] };
  knowledge: { total: number; papers_summarized: number; papers_retrieved_unread: number; by_kind: Record<string, number> };
  ideas: Idea[]; selected: string[]; queued: string[]; forward: ForwardEntry[];
  learned: string[]; weaknesses: string[]; plan: string[]; trials_all_time: number;
  steps: { step: string; ok: boolean; seconds: number; error?: string }[];
  problems?: Record<string, ProblemSummary>; skipped_problems?: Record<string, string>;
};

export type Experiment = {
  id: string; cycle: string; problem?: string; model_id: string; data: string; champion: string; verdict: string; outcome: string;
  hypothesis?: string; success_rule?: string; registered_at?: string; completed_at?: string;
  brier_diff?: number | null; brier_ci?: [number, number] | null; p?: number | null; holm?: boolean | null; family_size?: number | null;
  n?: number | null; events?: number | null;
};

export type Mistake = {
  id: string; source: string; model_id: string; ticker: string; event_ticker: string; as_of: string; horizon_h?: number;
  predicted_yes: number | null; outcome: number | string; prob_given_to_outcome?: number; confidence?: number;
  severity: string; cause: string; prevention: string; data_flags: string[]; conditions_changed: boolean | null;
};

export type Knowledge = { id: string; kind: string; title: string; authors?: string; year?: number; link?: string; summary?: string; status: string; source: string; applied_in?: string; published?: string };

export type EvolutionFile = {
  generated_at: string | null; problem: string; champion: string;
  champions?: Record<string, string>; problem_names?: Record<string, string>; fixes?: Fix[];
  champion_history: { problem?: string; model_id: string; previous: string; via: string; decided_by: string; recorded_at: string }[];
  schedule: { weekday: string; time: string; timezone: string; next_run: string | null };
  latest: Latest | null;
  history: { cycle: string; at: string; champion: string; champion_brier: number | null; champion_log_loss: number | null; champion_ece: number | null; champion_accuracy: number | null; best_challenger: string | null; best_challenger_brier: number | null; experiments: number; passed: number; new_mistakes: number; forward_rows: number; diag_fail: number; diag_warn: number; seconds: number }[];
  experiments: Experiment[]; trials_all_time: number;
  mistakes: { total: number; by_cause: Record<string, number>; by_source: Record<string, number>; worst: Mistake[]; confident_misses: number };
  issues: { check: string; name: string; first_seen: string; last_seen: string; status: "open" | "resolved"; detail: string }[];
  knowledge: Knowledge[]; knowledge_stats: { total: number; by_kind: Record<string, number>; papers_summarized: number; papers_retrieved_unread: number };
  models: { id: string; status: string; frozen_at?: string; spec_hash?: string; experiment?: string; reason?: string; recorded_at?: string }[];
  approvals: { id: string; model_id: string; replaces: string; status: string; recorded_at: string; decided_by?: string }[];
  reports: string[]; report_latest: string | null;
  ledger: Record<string, number>; ledger_ok: boolean; guardrails: string[];
};
