"""The weekly research cycle.

    python src/evolve.py run [--manual] [--offline]

Steps (each recorded in the cycles ledger with its timing):
    0  diagnostics           self-checks before trusting anything
    1  analyze               walk-forward predictions for every model; forward scores for the champion
    2  mistakes              record every wrong-side prediction and losing paper trade
    3  root causes           segment tests: learnable pattern or ordinary uncertainty?
    4  research              library refresh: weekly paper search, data-source review
    5  ideas                 generate and rank improvement ideas (at least 10)
    6  select                the best runnable ideas within the experiment limit
    7  develop               runnable ideas are implemented models; others are queued for a coding session
    8  train and test        pre-registered dev-gate experiments
    9  compare               against champion, baselines, market and previous models (and forward gate)
    10 reject                failures recorded like successes
    11 prepare               validated challengers become pending approvals (never auto-promoted)
    12 document              knowledge entries, weekly report, dashboard export
    13 schedule              next run time

The cycle reads data/apex.db read-only, writes only under data/evolution/ and the dashboard's
evolution.json, holds its own lock and refuses to run while the daily pipeline is running.
"""

import json
import os
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from evolution import arena, dataset, diagnostics, guard, ideas as ideas_mod, knowledge, mistakes, report
from evolution.ledger import Ledger, now_iso
from evolution.models import ZOO

CENTRAL = ZoneInfo("America/Chicago")
SCHEDULE = {"weekday": 6, "time": "09:00", "timezone": "America/Chicago"}  # Sundays 9:00 AM Central


def next_run(now: datetime) -> datetime:
    local = now.astimezone(CENTRAL)
    days = (SCHEDULE["weekday"] - local.weekday()) % 7
    cand = local.replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=days)
    if cand <= local:
        cand += timedelta(days=7)
    return cand.astimezone(timezone.utc)


class Steps:
    def __init__(self):
        self.log = []

    def run(self, name: str, fn):
        t0 = time.perf_counter()
        try:
            out = fn()
            self.log.append({"step": name, "ok": True, "seconds": round(time.perf_counter() - t0, 2)})
            return out
        except guard.BudgetExceeded:
            raise
        except Exception as e:  # noqa: BLE001 - record and continue where later steps can
            self.log.append({"step": name, "ok": False, "seconds": round(time.perf_counter() - t0, 2),
                             "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]})
            return None


def run(trigger: str = "scheduled", offline: bool = False, led: Ledger | None = None,
        db_path: Path = dataset.DB_PATH, snapshots: Path = dataset.SNAPSHOTS, export: bool = True) -> dict:
    led = led or Ledger()
    with guard.CycleLock(pipeline_lock=Path("data/.pipeline.lock"), path=led.root.parent / ".evolution.lock"):
        return _run(led, trigger, offline, db_path, snapshots, export)


def _run(led: Ledger, trigger: str, offline: bool, db_path: Path, snapshots: Path, export: bool) -> dict:
    budget = guard.Budget()
    started = datetime.now(timezone.utc)
    cycle_id = started.strftime("C%Y%m%dT%H%MZ")
    led.backup()
    led.audit("evolution-engine", "cycle_start", {"cycle": cycle_id, "trigger": trigger})
    st = Steps()
    n_boot = guard.LIMITS["bootstrap_draws"]
    knowledge.seed(led)

    con = dataset.connect_ro(db_path) if db_path.exists() else None
    dev = dataset.dev_rows(snapshots)
    fp = dataset.data_fingerprint(dev)
    champion = arena.current_champion(led)
    fwd = st.run("forward data", lambda: dataset.forward_rows(con, exclude_events=dataset.holdout_events(snapshots))
                 if con else []) or []

    # 1 analyze
    budget.check("analyze")
    board = st.run("1 analyze", lambda: arena.leaderboard(dev, list(ZOO), budget))
    champ_fwd = arena.forward_preds(champion, dev, fwd, guard.FORWARD_START.isoformat()) if fwd else []

    # 0 diagnostics (needs the walk-forward predictions)
    diag = st.run("0 diagnostics", lambda: diagnostics.run_all(led, dev, con, board["preds"], board["table"],
                                                                champ_fwd, champion)) or []
    for d in diag:
        led.append("diagnostics", {"id": f"{cycle_id}:{d['id']}", "cycle": cycle_id, **d})
    dq = st.run("data quality", lambda: diagnostics.data_quality(con, started)) or []

    # 2 mistakes
    def do_mistakes():
        spec = arena.spec_hash(champion)
        n = mistakes.extract(led, board["preds"][champion], champion, spec, "walk-forward (dev months)", board["preds"])
        n += mistakes.extract(led, champ_fwd, champion, spec, "forward (live recorded)")
        if con:
            n += mistakes.paper_losses(led, [dict(r) for r in con.execute("SELECT * FROM paper_trades")])
        return n
    new_mistakes = st.run("2 mistakes", do_mistakes) or 0

    # 3 root causes
    patterns = st.run("3 root causes", lambda: mistakes.pattern_test(board["preds"][champion] + champ_fwd)) or []
    for p in patterns:
        if p["verdict"].startswith("learnable"):
            knowledge.remember(led, "pattern", f"{champion}:{p['segment']}:{fp}", f"{p['segment']}: {p['verdict']}",
                               f"Stated {p['stated_yes']:.1%} vs realized {p['realized_yes']:.1%}, n={p['n']}, "
                               f"z={p['z']:.2f}", f"cycle {cycle_id}")

    # 4 research
    research = {"found": 0, "new": 0, "errors": ["offline run"]} if offline else (
        st.run("4 research", lambda: knowledge.search_papers(led, guard.LIMITS["outside_requests"],
                                                             guard.LIMITS["outside_request_gap_s"]))
        or {"found": 0, "new": 0, "errors": ["search failed"]})

    # 5-7 ideas, select, develop
    idea_list = st.run("5 ideas", lambda: ideas_mod.generate(led, champion, fp, patterns, diag, board["table"])) or []
    for i in idea_list:
        led.append("ideas", {"id": f"{cycle_id}:{i['id']}", "cycle": cycle_id, **i})
    chosen = ideas_mod.select(idea_list, guard.LIMITS["max_experiments"])
    queued = [i for i in idea_list if not i["runnable"] and not i.get("model_id")]

    # 8-10 train, test, compare, reject
    hyps = {i["model_id"]: i["rationale"] for i in idea_list if i.get("model_id")}
    budget.check("experiments")
    dev_results = st.run("8 train and test", lambda: arena.dev_gate(led, cycle_id, dev, chosen, champion, board, fp,
                                                                    hyps, n_boot)) or []
    forward = st.run("9 forward gate", lambda: arena.forward_gate(led, cycle_id, dev, fwd, champion, n_boot)) or []

    # 11 prepare
    pending = [r for r in led.latest("approvals").values() if r.get("type") == "request" and r.get("status") == "pending"]

    # 12 document
    learned = []
    for e in dev_results:
        knowledge.remember(led, "finding", e["id"], f"{e['model_id']} vs {champion}: {e['verdict']}",
                           json.dumps({k: e["comparison"].get(k) for k in ("n", "events")} if e.get("comparison") else {}),
                           f"cycle {cycle_id}", experiment=e["id"])
        learned.append(f"{ZOO[e['model_id']].name}: {e['verdict']}.")
    best = next((r for r in board["table"] if r["model_id"] != champion and r["brier"] is not None), None)
    cb = next(r for r in board["table"] if r["model_id"] == champion)
    if best and cb["brier"] is not None:
        prior = arena.already_tested(led, best["model_id"], champion, fp)
        status = f"its test: {prior['verdict']}" if prior else "not yet tested against the champion"
        learned.append(f"Best non-champion on dev walk-forward: {best['name']} (Brier {best['brier']:.4f} vs champion "
                       f"{cb['brier']:.4f}); {status}. A lower raw score is not evidence until it survives the paired test.")
    simple = [r for r in board["table"] if r["family"] == "baseline" and r["brier"] is not None]
    if simple:
        learned.append(f"Naive CPI baselines score Brier {min(r['brier'] for r in simple):.3f} at best: the market "
                       f"remains far ahead of anything that ignores its price.")
    weaknesses = [f"Only {len(dataset.months(dev))} development months; small differences between calibrators can't be resolved.",
                  f"Forward evidence: {len(champ_fwd)} settled live-recorded contracts so far; confirmation needs "
                  f"{arena.FORWARD_MIN_ROWS}+ across {arena.FORWARD_MIN_EVENTS}+ releases.",
                  "One forecasting problem (CPI brackets). Payrolls, unemployment and Fed markets are recorded but not yet modeled."]
    weaknesses += [f"{d['name']}: {d['detail']}" for d in diag if d["status"] in ("fail", "warn")]
    plan = []
    cands = [m for m, r in led.latest("models").items() if r.get("status") == "candidate"]
    if cands:
        plan.append(f"Keep scoring frozen candidates on forward data: {', '.join(cands)}.")
    plan += [f"{i['title']} ({i['status']})" for i in queued[:5]]
    plan.append("Re-run diagnostics and the weekly paper search; review retrieved papers worth a summary.")

    trials = sum(1 for e in led.read("experiments") if e.get("status") == "registered")
    c = {"id": cycle_id, "trigger": trigger, "started_at": started.isoformat(timespec="seconds"),
         "seconds": budget.elapsed(), "champion": champion, "data_fingerprint": fp,
         "dev": dataset.describe(dev), "forward_rows": len(fwd), "leaderboard": board["table"],
         "forward_champion": arena.score(champ_fwd) if champ_fwd else {"n": 0},
         "diagnostics": diag, "data_quality": dq, "mistakes": {"new": new_mistakes, "summary": mistakes.summary(led)},
         "patterns": patterns, "research": research, "knowledge": knowledge.stats(led), "ideas": idea_list,
         "selected": chosen, "queued": [i["id"] for i in queued], "dev_results": dev_results, "forward": forward,
         "pending_approvals": pending, "learned": learned, "weaknesses": weaknesses, "plan": plan,
         "trials_all_time": trials, "next_run": next_run(started).isoformat(), "steps": st.log}
    prev = next((r for r in reversed(led.read("cycles")) if r.get("status") == "completed"), None)
    text = report.build(c, prev)
    c["report_path"] = report.save(led, c, text)
    c["seconds"] = budget.elapsed()
    slim = {k: v for k, v in c.items() if k not in ("ideas",)}
    slim["leaderboard"] = [{k: v for k, v in r.items() if k not in ("reliability_table", "monthly")} for r in c["leaderboard"]]
    led.append("cycles", {**slim, "status": "completed", "steps_ok": all(s["ok"] for s in st.log)})
    led.audit("evolution-engine", "cycle_end", {"cycle": cycle_id, "seconds": round(c["seconds"], 1),
                                                "experiments": len(dev_results), "steps_ok": all(s["ok"] for s in st.log)})
    if con:
        con.close()
    if export:
        from evolution import export as ex
        st.run("12 export", lambda: ex.export(led, c, text))
    return c


def main(argv: list[str]) -> int:
    try:
        c = run(trigger="manual" if "--manual" in argv else "scheduled", offline="--offline" in argv)
    except RuntimeError as e:
        print(f"SKIP evolution cycle: {e}")
        return 3
    print(f"cycle {c['id']}: {len(c['dev_results'])} experiments, {c['mistakes']['new']} new mistake records, "
          f"{len(c['ideas'])} ideas, report {c['report_path']}")
    for s in c["steps"]:
        print(f"{'OK ' if s['ok'] else 'ERR'} {s['step']} ({s['seconds']}s) {s.get('error', '')}")
    return 0 if all(s["ok"] for s in c["steps"]) else 1


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
