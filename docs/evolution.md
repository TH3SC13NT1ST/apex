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
| Approve / reject / roll back | `python src\evolve.py approve <request-id> --by Collin`, `reject <id> --by Collin --reason "..."`, `rollback --by Collin [--to model_id] [--problem <problem-id>]`. |
| Automated fixes | `python src\evolve.py fix` (after the scheduled cycle), `--dry-run` to preview. |
| More history | `python src\evolve.py fetch-history [--max N]`. |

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

- **Locked holdout.** For every problem, rows from events closing on or after 2025-09-01 are dropped as they are read and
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

## More forecasting problems (phase 2)

Besides headline CPI, the engine now models core CPI (KXCPICORE), nonfarm payrolls (KXPAYROLLS), the
unemployment rate (KXU3) and the Fed funds target (KXFED) bracket markets. Each problem has its own
champion (the market mid to start), leaderboard, mistake analysis, idea list, dev gate and forward gate.
A problem with fewer than 14 development months is listed as "not modeled yet" with the reason.

Their development data comes from Kalshi's free historical candles (`src/evolution/history.py`): for each
settled market, the hourly bid/ask candle that **ended** by 24 hours and by 1 hour before the close, the
same point-in-time rule as the CPI data. Files go to `data/raw/kalshi/candles/` and are never overwritten.
Markets in the locked holdout (closing on or after 2025-09-01) are skipped before any request, so their
prices are not even downloaded. `python src\evolve.py fetch-history` resumes the download; the weekly task
runs it with a 300-request cap. These problems only have market features (price, spread, horizon) for now,
so models that need the CPI nowcast are not run on them.

## Automated fixes (phase 2)

After each scheduled cycle, `python src\evolve.py fix` (`src/evolution/fixer.py`) looks at the checks that
**failed** in that cycle. For each fixable one (tests, predictions, fees, leakage, holdout, secrets, data;
never the ledger), at most 2 a week and each at most once every 7 days, it:

1. creates a git worktree on a new branch `evolution-fix/<check>-<date>` (outside the repo, in
   `..\apex-worktrees\`), so the working copy the scheduled tasks use is never touched;
2. runs a headless Claude Code session there with a fixed prompt: reproduce, find the root cause, make the
   smallest fix, add a regression test, write `FIX_NOTES.md`, commit. If the cause is the data or the
   exchange rather than the code, it must explain that instead of changing logic to hide it. The session
   can only read and edit files, run the tests and make local commits: no push, merge, web access or
   other tools, a 30-minute limit, and no saved session;
3. validates the branch itself, not trusting the session: at least one commit, nothing under `data/`,
   `web/public/data/`, `.github/`, `scripts/` or `.env` touched, a test added whenever code changed, the
   full test suite passing, the original check no longer failing (re-run on the real data with the
   branch's code), and the secrets scan clean;
4. only if all of that passes, pushes the branch and records a compare link. It never opens or merges a
   pull request into a working branch: Collin reviews and merges.

Every attempt, including failed ones, is recorded in the ledger (`approvals`, type `fix`) and shown on the
dashboard's Diagnostics tab. `python src\evolve.py fix --dry-run` shows what it would do and the prompt.

## Roadmap

1. Forward data: score the champion and frozen candidates as CPI markets settle (automatic).
2. Done in phase 2: core CPI, payrolls, unemployment and Fed markets. Next: problem-specific point-in-time
   features (consensus forecasts, claims data) and the multi-outcome Fed decision markets.
3. Point-in-time macro data (ALFRED vintages, Treasury breakevens), each evaluated for licence and leakage.
4. Online recalibration from settled forward data; conformal intervals for the CPI print.
5. Gradient boosting once there are about 2,000 forward contracts; deep models only far beyond that.

## First multi-problem cycle (C20261219T0533Z)

| Problem | Dev releases (contracts) | Market Brier | Best alternative | Verdict |
|---|---|---|---|---|
| CPI, headline | 38 (525) | 0.0883 | equal-weight ensemble 0.0807 | already tested, not significant |
| CPI, core | 38 (490) | 0.0890 | Bayesian logistic 0.0877 | 6 tested, none significant |
| Nonfarm payrolls | 29 (398) | 0.1324 | binned 0.1360 (worse) | 6 tested, none significant |
| Unemployment rate | 49 (601) | 0.1061 | binned 0.1071 (worse) | 6 tested, none significant |
| Fed funds target | 31 (291) | 0.0036 | isotonic 0.0000 | isotonic and binned frozen for forward confirmation |

The Fed result is real but tiny in money terms: a day before a decision these markets already sit at 1-3 cents
or 97-99 cents, and recalibration only pushes them closer to 0 or 1. After fees there is almost nothing to trade.
It still has to pass the forward gate and Collin's approval like any challenger.
