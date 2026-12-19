# APEX Evolution Engine

The Evolution Engine is APEX's weekly research loop. It audits APEX's own predictions, records every
mistake, asks whether those mistakes form a learnable pattern or are ordinary uncertainty, searches for
new research, ranks improvement ideas, tests the runnable ones against the current champion under
pre-registered rules, and writes an honest report. It never trades, never edits raw data or past
results, and never promotes a model without a person's approval.

Phase 1 (this branch) is the scaffolding that makes "getting smarter" measurable. It does **not** claim
APEX is smarter today: the first cycles found nothing that beats the market price, and the report says so.

## Run it

| What | How |
|---|---|
| Scheduled | Windows Task Scheduler, **"APEX weekly research cycle"**, Sundays 9:00 AM Central, catches up if the laptop was asleep (`scripts/register_evolution_task.ps1`, runs `scripts/evolution_weekly.cmd`). |
| From the dashboard | Evolution Engine page, **Run research cycle** (local server only, from this computer, at most once an hour). |
| From a terminal | `.venv\Scripts\python src\evolve.py run --manual` (add `--offline` to skip the paper search). |
| Status | `python src\evolve.py status`, `python src\evolve.py verify` (ledger tamper check), `python src\evolve.py diagnose`. |
| Approve / reject / roll back | `python src\evolve.py approve <request-id> --by Collin`, `reject <id> --by Collin --reason "..."`, `rollback --by Collin [--to model_id]`. |

A cycle takes about a minute (most of it is the polite paper search). Logs: `logs\evolution.log`.
Reports: `data\evolution\reports\<cycle>.md` and the dashboard's Weekly report tab.

## The weekly cycle

| # | Step | What happens |
|---|---|---|
| 0 | Diagnostics | Ledger tamper check, holdout guard, leakage canary (a model trained on shuffled labels must not beat the market), overfitting gap, invalid probabilities, crossed/duplicate quotes, collection gaps, paper-trade fee recomputation, calibration drift, secrets scan, full test suite. |
| 1 | Analyze | Walk-forward predictions for every model in the zoo on development months; forward scores for the champion. |
| 2 | Mistakes | Every wrong-side prediction and losing paper trade goes to the permanent mistake database. |
| 3 | Root causes | Segment tests (exact Poisson-binomial, Benjamini-Hochberg): learnable pattern or ordinary uncertainty? |
| 4 | Research | arXiv search (free, no key, at most 6 queries, 5 s apart); new papers stored as *retrieved, not read*. |
| 5 | Ideas | 10+ ideas from mistakes, diagnostics, the model zoo and a literature/data backlog; score = impact x evidence x feasibility. |
| 6-7 | Select, develop | The best runnable ideas (implemented models not yet tested on this data), up to 8. Ideas that need new code are queued for a reviewed coding session. |
| 8-10 | Train, test, compare, reject | Pre-registered dev-gate experiments vs the champion; the forward gate for frozen candidates. Failures recorded like successes. |
| 11 | Prepare | A challenger that passes both gates becomes a pending approval. |
| 12 | Document | Knowledge entries, weekly report, dashboard export. |
| 13 | Schedule | Next run time recorded. |

## Champion vs challenger

The first problem is "probability that a Kalshi CPI bracket resolves YES". The champion starts as the
market's own mid price (`market_mid_v1`), because nothing has beaten it. A challenger must pass:

1. **Development gate.** Walk-forward on dev months (each month predicted by a model fitted only on
   contracts that closed before it). Paired Brier comparison on identical rows, resampling whole CPI
   releases; Holm correction across all challengers tested that cycle; no deterioration beyond tolerance
   in log loss (+0.005), calibration error (+0.02) or simulated P&L after fees. Dev data is fixed, so each
   challenger is tested there **once** per champion. Re-testing can't add evidence, only false discoveries.
2. **Forward gate.** A passing challenger is frozen (timestamped) and scored only on live-recorded markets
   that settle after it froze: at least 4 releases and 60 contracts, and its Brier interval must be below
   the champion's.
3. **Your approval.** Then `approve`. Roll back any time; history is append-only.

The champion does not trade. Paper strategies stay frozen and versioned in `src/paper.py`; a new champion
is evidence for a new paper-strategy version, which is a separate reviewed change.

Metrics reported: Brier, log loss, accuracy, precision/recall, expected calibration error, Murphy
decomposition, reliability table, accuracy-at-coverage and AURC (so abstaining can't look like skill),
simulated trades after Kalshi fees with coverage, win rate, P&L interval and max drawdown, compute time.

## Model zoo (phase 1)

Market mid (champion), base rate, last-print normal, 12-month-average normal, Cleveland Fed nowcast
normal (previous model), binned recalibration, Platt scaling (plus by horizon), isotonic, beta calibration,
market + nowcast logistic blend, equal-weight market/nowcast ensemble, Bayesian logistic with a Laplace
posterior (per-prediction uncertainty for abstention). All in NumPy; no new dependencies.

Deliberately **not** yet: gradient boosting, neural nets, transformers, reinforcement learning, sentiment.
With 38 development months (525 contracts) they would fit noise. They sit in the idea backlog with what
unblocks each (more forward data, more forecasting problems, an approved dependency or data licence).

## Integrity rules (enforced in code)

- **Locked CPI holdout.** Rows from events closing on or after 2025-09-01 are dropped as they are read and
  `guard.assert_no_holdout` raises if any reach a model. There is no unlock switch.
- **Forward data** starts 2026-12-18 and is only scored for models frozen before the quote was recorded.
- **Ledger.** `data/evolution/ledger/*.jsonl`, append-only, SHA-256 hash-chained per stream. Editing or
  deleting any past record breaks the chain; diagnostics check it every cycle. Backed up to
  `data/evolution/backups/` before each cycle (12 kept), and to the private data repo if `data\` is one.
- **Read-only on the dashboard database.** The cycle opens `data/apex.db` read-only and refuses to start
  while the daily pipeline holds its lock.
- **Limits.** 30-minute budget, 8 experiments, 2,000 bootstrap draws, 6 outside requests per cycle. No paid
  APIs, accounts or compute without Collin's approval.
- **Multiple testing.** Every registered experiment counts toward the all-time trial count shown on the
  dashboard; per-cycle Holm; FDR for mistake segments (about 7% of weeks will flag a spurious segment on
  perfectly calibrated data, which is why a flagged segment only creates an idea, never a model change).

## Automated fixes (phase 2, needs approval)

Today a failed check becomes an issue (open until a later check passes) and a ranked idea with the
evidence. The proposed next step is a weekly Claude Code session that takes open issues, reproduces each
in a git worktree, writes the fix and a regression test, runs the suite and opens a draft PR for review.
That runs code generation on this machine on a schedule, so it waits for Collin's go-ahead.

## Roadmap

1. Forward data: score the champion and frozen candidates as CPI markets settle (automatic).
2. More problems: payrolls, unemployment and Fed markets from the same free Kalshi API (more independent
   observations per month; needed before any heavier model is fair).
3. Point-in-time macro data (ALFRED vintages, Treasury breakevens), each evaluated for licence and leakage.
4. Online recalibration from settled forward data; conformal intervals for the CPI print.
5. Gradient boosting once there are about 2,000 forward contracts; deep models only far beyond that.
