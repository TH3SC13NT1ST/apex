"""Self-diagnostics, run at the start of every cycle (and on demand: `python src/evolve.py diagnose`).

Each check returns ok / warn / fail / skipped with the evidence. A failure never edits anything: it
becomes an issue record with a reproduction command and a proposed next step, and an idea in the
ranked list. Code fixes go through a reviewed branch and the test suite, never straight to the
running system (docs/evolution.md, "Automated fixes").
"""

import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from evolution import guard, scoring
from evolution.ledger import Ledger

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?i)(api[_-]?key|secret|password|passphrase|token)\s*[:=]\s*['\"][A-Za-z0-9/+_\-]{12,}['\"]"),
    re.compile(r"ghp_[A-Za-z0-9]{30,}"),
    re.compile(r"sk-[A-Za-z0-9]{30,}"),
]


def check(cid: str, name: str, fn) -> dict:
    t0 = time.perf_counter()
    try:
        status, detail, evidence = fn()
    except Exception as e:  # noqa: BLE001 - a crashing check is itself a finding
        status, detail, evidence = "fail", f"check crashed: {type(e).__name__}: {e}", {}
    return {"id": cid, "name": name, "status": status, "detail": detail, "evidence": evidence,
            "seconds": round(time.perf_counter() - t0, 3)}


def ledger_integrity(led: Ledger):
    v = led.verify()
    broken = {s: r for s, r in v.items() if not r["ok"]}
    if broken:
        return "fail", f"hash chain broken in {', '.join(broken)}: a past record was edited or removed", broken
    return "ok", f"{sum(r['records'] for r in v.values())} records, every chain intact", v


def holdout_guard(dev: list[dict], others: dict[str, list[dict]] | None = None):
    sets = {"kalshi_cpi_brackets": dev, **(others or {})}
    ev = {}
    for name, rows in sets.items():
        guard.assert_no_holdout(rows)
        ev[name] = {"rows": len(rows), "newest_close": max(r["close_time"] for r in rows)[:10] if rows else None}
    n = sum(v["rows"] for v in ev.values())
    return "ok", f"{n} dev rows across {len(sets)} problems, all closing before the {guard.HOLDOUT_START.date()} holdout", ev


def leakage_canary(dev: list[dict]):
    """Shuffle outcomes within the training data: a model fitted on noise must not beat the market.
    If it does, something leaks future information into the walk-forward."""
    from evolution.models import ZOO, walk_forward
    rng = np.random.default_rng(7)
    shuffled = [dict(r) for r in dev]
    ys = rng.permutation([r["outcome"] for r in shuffled])
    for r, y in zip(shuffled, ys):
        r["outcome"] = int(y)
    pr = [p for p in walk_forward(ZOO["market_platt_v1"], shuffled) if p["p"] is not None]
    real = {(r["ticker"], r["as_of"]): r["outcome"] for r in dev}
    y = [real[(p["ticker"], p["as_of"])] for p in pr]
    b_noise = scoring.brier([p["p"] for p in pr], y)
    b_mkt = scoring.brier([p["mid"] for p in pr], y)
    if b_noise < b_mkt:
        return "fail", f"model trained on shuffled labels beat the market ({b_noise:.4f} < {b_mkt:.4f}): leakage", {}
    return "ok", f"noise-trained model Brier {b_noise:.4f} vs market {b_mkt:.4f}: no sign of leakage", {}


def overfitting(dev: list[dict], board: list[dict], preds: dict):
    """In-sample vs walk-forward Brier for fitted models, on the same rows. A large gap means the model
    memorizes. Models with fewer than 2 fitted parameters are skipped: for them a gap reflects the base
    rate drifting over time, not memorization."""
    from evolution.models import ZOO
    gaps = {}
    for row in board:
        m = ZOO[row["model_id"]]
        if m.complexity < 2 or row["brier"] is None or m.fit.__name__ == "_no_fit":
            continue
        scored = {(p["ticker"], p["as_of"]) for p in preds[row["model_id"]] if p["p"] is not None}
        rows = [r for r in dev if (r["ticker"], r["as_of"]) in scored]
        p, _ = m.predict(m.fit(dev), rows)
        ok = ~np.isnan(p)
        ins = scoring.brier(p[ok], [r["outcome"] for r, k in zip(rows, ok) if k])
        gaps[row["model_id"]] = {"in_sample": ins, "walk_forward": row["brier"], "gap": row["brier"] - ins}
    worst = max(gaps.items(), key=lambda kv: kv[1]["gap"]) if gaps else None
    if worst and worst[1]["gap"] > 0.01:
        return "warn", f"{worst[0]} scores {worst[1]['gap']:.4f} worse out of sample than in sample", gaps
    return "ok", "in-sample and walk-forward Brier within 0.01 for every fitted model", gaps


def invalid_predictions(board: dict):
    bad = {mid: sum(1 for p in pr if p["p"] is not None and not 0 <= p["p"] <= 1) for mid, pr in board.items()}
    bad = {k: v for k, v in bad.items() if v}
    if bad:
        return "fail", f"probabilities outside [0, 1]: {bad}", bad
    return "ok", "all predictions are valid probabilities", {}


def data_integrity(con):
    if con is None:
        return "skipped", "no database (data/apex.db) on this machine", {}
    ev = {}
    ev["crossed_quotes"] = con.execute("SELECT COUNT(*) FROM market_snapshots WHERE yes_bid > yes_ask").fetchone()[0]
    ev["out_of_range"] = con.execute("SELECT COUNT(*) FROM market_snapshots WHERE yes_bid < 0 OR yes_ask > 1").fetchone()[0]
    ev["dup_runs_same_minute"] = con.execute(
        "SELECT COUNT(*) FROM (SELECT substr(recorded_at,1,16) k, COUNT(*) c FROM collection_runs GROUP BY k HAVING c > 1)").fetchone()[0]
    ev["settled_without_value"] = con.execute(
        "SELECT COUNT(*) FROM markets WHERE result IN ('yes','no') AND settled_value IS NULL").fetchone()[0]
    ev["failed_runs"] = con.execute("SELECT COUNT(*) FROM collection_runs WHERE status = 'failed'").fetchone()[0]
    problems = [k for k in ("crossed_quotes", "out_of_range", "dup_runs_same_minute") if ev[k]]
    if problems:
        return "fail", "data problems: " + ", ".join(f"{k}={ev[k]}" for k in problems), ev
    if ev["failed_runs"]:
        return "warn", f"{ev['failed_runs']} failed collection runs on record", ev
    return "ok", "no crossed, out-of-range or duplicated quotes", ev


def collection_gaps(con, now: datetime):
    if con is None:
        return "skipped", "no database", {}
    from pipeline import missed_days
    from zoneinfo import ZoneInfo
    local = now.astimezone(ZoneInfo("America/Chicago"))
    missed = [d for d in missed_days(con, local.date()) if local.hour >= 9 or d != local.date().isoformat()]
    last = con.execute("SELECT MAX(recorded_at) FROM collection_runs WHERE status IN ('ok','partial')").fetchone()[0]
    hours = (now - datetime.fromisoformat(last)).total_seconds() / 3600 if last else None
    ev = {"missed_days": missed, "hours_since_last_collection": hours}
    if hours is None or hours > 48:
        return "fail", f"no successful collection in {hours or 'ever'} hours", ev
    if missed:
        return "warn", f"{len(missed)} day(s) without a successful collection: {', '.join(missed[-5:])}", ev
    return "ok", f"last collection {hours:.0f} h ago, no missed days", ev


def fee_math(con):
    """Recompute every Kalshi paper trade's fee with the published formula."""
    if con is None:
        return "skipped", "no database", {}
    import math
    bad = []
    for t in con.execute("SELECT strategy, ticker, side, quantity, entry_price, entry_fee FROM paper_trades"):
        if t["side"] in ("yes", "no"):
            fee = math.ceil(round(0.07 * t["quantity"] * t["entry_price"] * (1 - t["entry_price"]) * 100, 6)) / 100
            if abs(fee - t["entry_fee"]) > 1e-9:
                bad.append({"ticker": t["ticker"], "stored": t["entry_fee"], "recomputed": fee})
        elif t["entry_fee"] < 0:
            bad.append({"ticker": t["ticker"], "stored": t["entry_fee"]})
    if bad:
        return "fail", f"{len(bad)} paper trades with a fee that doesn't match the formula", {"trades": bad[:20]}
    n = con.execute("SELECT COUNT(*) FROM paper_trades").fetchone()[0]
    return "ok", f"fees on {n} paper trades match the Kalshi formula", {}


def calibration_drift(champ_dev: list[dict], champ_fwd: list[dict]):
    d = [r for r in champ_dev if r["p"] is not None]
    f = [r for r in champ_fwd if r["p"] is not None]
    if len(f) < 30:
        return "skipped", f"needs 30 settled forward contracts to compare (have {len(f)})", {"forward_n": len(f)}
    bd = scoring.brier([r["p"] for r in d], [r["outcome"] for r in d])
    bf = scoring.brier([r["p"] for r in f], [r["outcome"] for r in f])
    z, pv = scoring.poisson_binomial_z([r["p"] for r in f], [r["outcome"] for r in f])
    ev = {"dev_brier": bd, "forward_brier": bf, "forward_calibration_z": z, "p_value": pv}
    if pv < 0.01:
        return "warn", f"forward outcomes inconsistent with stated probabilities (z = {z:.2f})", ev
    return "ok", f"forward Brier {bf:.4f} vs dev {bd:.4f}; calibration consistent (p = {pv:.2f})", ev


def secrets_scan():
    try:
        files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True, timeout=30).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return "skipped", "git not available", {}
    hits, tracked_data = [], [f for f in files if f.startswith(("data/", "web/public/data/")) or f.endswith(".env")]
    for f in files:
        if not f.endswith((".py", ".ts", ".tsx", ".json", ".yml", ".yaml", ".cmd", ".ps1", ".md", ".toml", ".txt", ".js")):
            continue
        try:
            text = Path(f).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                hits.append(f)
                break
    if hits or tracked_data:
        return "fail", f"possible secrets in {hits} / private data tracked by git: {tracked_data}", {"files": hits, "data": tracked_data}
    return "ok", f"{len(files)} tracked files scanned: no key patterns, no private data tracked", {}


def test_suite():
    if os.environ.get("APEX_EVOLUTION_SKIP_TESTS") == "1":
        return "skipped", "skipped (running inside the test suite)", {}
    t0 = time.perf_counter()
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "--no-header", "-p", "no:cacheprovider"],
                           capture_output=True, text=True, timeout=guard.LIMITS["test_timeout_s"],
                           env={**os.environ, "APEX_EVOLUTION_SKIP_TESTS": "1"})
    except subprocess.TimeoutExpired:
        return "fail", "test suite timed out", {}
    tail = (r.stdout or "").strip().splitlines()[-1:] or [""]
    ev = {"seconds": round(time.perf_counter() - t0, 1), "summary": tail[0]}
    return ("ok" if r.returncode == 0 else "fail"), f"pytest: {tail[0]}", ev


def run_all(led: Ledger, dev: list[dict], con, board: dict, leaderboard: list[dict], champ_fwd: list[dict],
            champion: str, now: datetime | None = None, other_rows: dict[str, list[dict]] | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    return [
        check("ledger", "Audit ledger integrity (tamper check)", lambda: ledger_integrity(led)),
        check("holdout", "Locked holdouts untouched (every problem)", lambda: holdout_guard(dev, other_rows)),
        check("leakage", "Look-ahead / leakage canary", lambda: leakage_canary(dev)),
        check("overfit", "Overfitting: in-sample vs walk-forward gap", lambda: overfitting(dev, leaderboard, board)),
        check("predictions", "Invalid predictions", lambda: invalid_predictions(board)),
        check("data", "Data integrity (crossed, out-of-range, duplicate quotes)", lambda: data_integrity(con)),
        check("collection", "Data pipeline gaps and freshness", lambda: collection_gaps(con, now)),
        check("fees", "Financial calculations (paper trade fees)", lambda: fee_math(con)),
        check("calibration", "Champion calibration drift on forward data",
              lambda: calibration_drift(board.get(champion, []), champ_fwd)),
        check("secrets", "Security: secrets and private data in git", secrets_scan),
        check("tests", "Automated test suite", test_suite),
    ]


def data_quality(con, now: datetime) -> list[dict]:
    """Objective per-source quality components (no blended 'score'): freshness, completeness, validity."""
    if con is None:
        return []
    out = []
    snaps = con.execute("SELECT COUNT(*), MAX(recorded_at) FROM market_snapshots").fetchone()
    bad = con.execute("SELECT COUNT(*) FROM market_snapshots WHERE yes_bid > yes_ask OR yes_ask > 1 OR yes_bid < 0").fetchone()[0]
    runs = con.execute("SELECT status FROM collection_runs").fetchall()
    ok_runs = sum(1 for r in runs if r[0] in ("ok", "partial"))

    def hours(ts):
        return (now - datetime.fromisoformat(ts)).total_seconds() / 3600 if ts else None
    out.append({"source": "Kalshi live quotes", "rows": snaps[0], "hours_since_update": hours(snaps[1]),
                "valid_share": 1 - bad / snaps[0] if snaps[0] else None,
                "run_success_share": ok_runs / len(runs) if runs else None,
                "checks_passed": sum([bool(snaps[0]), bad == 0, (hours(snaps[1]) or 99) < 30, ok_runs == len(runs)]),
                "checks_total": 4})
    nc = con.execute("SELECT COUNT(*), MAX(recorded_at), SUM(cpi IS NULL) FROM nowcasts").fetchone()
    out.append({"source": "Cleveland Fed nowcast", "rows": nc[0], "hours_since_update": hours(nc[1]),
                "valid_share": 1 - (nc[2] or 0) / nc[0] if nc[0] else None, "run_success_share": None,
                "checks_passed": sum([bool(nc[0]), not nc[2], (hours(nc[1]) or 99) < 30]), "checks_total": 3})
    etf = con.execute("SELECT COUNT(*), MAX(date) FROM etf_prices").fetchone()
    age = (now - datetime.fromisoformat(etf[1] + "T21:00:00+00:00")).total_seconds() / 3600 if etf[1] else None
    out.append({"source": "ETF adjusted closes", "rows": etf[0], "hours_since_update": age, "valid_share": None,
                "run_success_share": None, "checks_passed": sum([bool(etf[0]), (age or 999) < 96]), "checks_total": 2})
    st = con.execute("SELECT COUNT(*), SUM(result IN ('yes','no')), SUM(result IN ('yes','no') AND settled_value IS NULL) "
                     "FROM markets").fetchone()
    out.append({"source": "Kalshi settlements", "rows": st[0], "hours_since_update": None,
                "valid_share": 1 - (st[2] or 0) / st[1] if st[1] else None, "run_success_share": None,
                "checks_passed": sum([bool(st[1]), not st[2]]), "checks_total": 2})
    return out
