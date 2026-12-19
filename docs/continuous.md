# Continuous monitoring and automatic trading

Full feasibility assessment: the "APEX continuous monitoring: feasibility assessment" doc
(https://claude.ai/artifact/7nfiNqvTTqh8vbmZmJYBP1).

| Piece | File | How it runs |
|---|---|---|
| Continuous recorder | `src/stream.py` | Task "APEX continuous recorder" (`scripts/register_stream_task.ps1`): starts at sign-in, re-checked every 5 min. Public REST, every 60 s, writes only changes to `data/stream/<day>/` (quotes, books near close, alerts), `gaps.jsonl`, `status.json`. |
| Live monitor | `src/monitor.py`, `web/src/pages/Monitor.tsx` | Recorder refreshes `web/public/data/monitor.json` every 10 min. |
| Automatic trading | `src/autotrade.py` | Called by the recorder each pass. Paper: one $250 account per frozen Evolution candidate. Log: `data/autotrade/ledger/` (hash-chained). |
| Frequency experiment | `src/evolution/frequency.py` | `python src/evolve.py frequency fetch` then `frequency run`. |

## Real money (off)

Live orders need all of: `data/autotrade/live.json` written by Collin with `python src/autotrade.py setup` (saves the key, disarmed) and armed with `python src/autotrade.py arm`
(typed confirmation, key ID, key file outside the repo); the strategy's id in its `strategies` list (empty by
default); no `data/autotrade/STOP` file. Caps in code: $5 per order, $25 new risk per day, $250 open in total.
Orders are Kalshi V2 immediate-or-cancel limit orders at the quoted price. `python src/autotrade.py check`
tests the key with a read-only balance request. Claude never writes live.json or switches live trading on.

## First frequency result (2026-12-19)

2,307 forecasts, 1,190 dev contracts, 195 releases. Freshest price vs once-a-day price: Brier -0.0014
(95% CI -0.0042 to +0.0013), not significant. 1-hour momentum/range features made forecasts worse
(+0.0022, CI +0.0009 to +0.0036). The archive only has minutes with trades; re-run on live recorder quotes.
