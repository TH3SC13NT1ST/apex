"""The daily job: record -> ingest -> settle -> ETF prices -> paper trades -> research -> health -> export.

Run it from the repo root:
    python src/pipeline.py              # everything after recording (use when files already exist)
    python src/pipeline.py --record     # also record live Kalshi prices first (what the schedulers run)
    python src/pipeline.py --rebuild    # delete data/apex.db and rebuild it from the raw files
    python src/pipeline.py --etf        # also download fresh ETF prices

Environment:
    APEX_SOURCE=laptop|cloud   which machine this is (labels runs and state files; default laptop)
    APEX_PAPER=0               skip paper trading here (when another machine is the paper trader)
    APEX_SITE_PASSPHRASE=...   encrypt the exported site data

The database is a cache. Everything in it comes from raw files plus data/state/ (live decisions
such as paper trades), so a fresh machine rebuilds it automatically when data/apex.db is missing.

Each step runs even if an earlier one failed, and every failure becomes a notification and a
red mark on the dashboard's System page. The job exits non-zero if any step failed, so the
scheduler (Task Scheduler or GitHub Actions) also reports it.
"""

import csv
import json
import os
import statistics
import sys
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import ingest
import paper
import research
import settle
from store import DB_PATH, dump_state, load_state, notify, open_db, rows

CENTRAL = ZoneInfo("America/Chicago")
ETF_RAW = Path("data/raw/etf")


# ---------- models the paper strategies need ----------

def fade_model():
    """Calibration from DEV-month snapshots only (CPI events closing before the holdout)."""
    from nowcast_model import HOLDOUT_START
    path = Path("data/processed/cpi_snapshots.csv")
    with path.open(encoding="utf-8") as f:
        dev = [{"mid": float(r["mid"]), "outcome": int(r["outcome"])} for r in csv.DictReader(f)
               if datetime.fromisoformat(r["close_time"]) < HOLDOUT_START]
    return paper.calibration_model(dev)


def nowcast_sigma() -> float:
    """Spread of the nowcast's misses over the last 24 released months (same method as Step 5)."""
    import nowcast_model as nm
    from baseline import load_releases
    from fetch_candles import latest_markets_file
    markets = json.loads(latest_markets_file().read_text(encoding="utf-8"))["markets"]
    nowcasts = nm.load_nowcasts()
    misses = []
    for r in load_releases(markets):
        pts = nowcasts.get(nm.target_month(r["event"]))
        nc = nm.nowcast_before(pts, r["known_at"]) if pts else None
        if nc is not None and r["event"] != "KXCPI-25OCT":
            misses.append(r["value"] - nc)
    return max(statistics.pstdev(misses[-24:]), 0.05)


def nowcast_lookup(con):
    import nowcast_model as nm

    def f(event_ticker: str) -> float | None:
        y, m = nm.target_month(event_ticker)
        r = con.execute("SELECT cpi FROM nowcasts WHERE target_month = ? ORDER BY recorded_at DESC LIMIT 1",
                        (f"{y:04d}-{m:02d}",)).fetchone()
        return r["cpi"] if r else None
    return f


# ---------- ETF prices ----------

def fetch_etfs() -> str:
    import fetch_etfs
    fetch_etfs.main()
    # Keep the newest file and the first file of each month; the rest repeat the same history.
    files = sorted(ETF_RAW.glob("etf_prices_*.csv"))
    keep, seen = {files[-1]}, set()
    for f in files:
        month = f.name[11:17]
        if month not in seen:
            seen.add(month)
            keep.add(f)
    for f in files:
        if f not in keep:
            f.unlink()
    return f"{len(keep)} ETF price files kept"


# ---------- health ----------

def missed_days(con, today: date) -> list[str]:
    """Central-time days since collection began with no successful (ok/partial) run."""
    runs = rows(con, "SELECT recorded_at, status FROM collection_runs")
    if not runs:
        return []
    good = {datetime.fromisoformat(r["recorded_at"]).astimezone(CENTRAL).date()
            for r in runs if r["status"] in ("ok", "partial")}
    first = min(datetime.fromisoformat(r["recorded_at"]).astimezone(CENTRAL).date() for r in runs)
    out, d = [], first
    while d <= today:
        if d not in good:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def health(con, now: datetime) -> dict:
    today = now.astimezone(CENTRAL).date()
    # Today's 7:00 AM run may simply not have happened yet.
    due_today = now.astimezone(CENTRAL).hour >= 9
    missed = [d for d in missed_days(con, today) if due_today or d != today.isoformat()]
    for d in missed:
        notify(con, now.isoformat(), "error", "collection", f"no successful data collection on {d}", f"missed:{d}")
    for r in rows(con, "SELECT run_id, recorded_at, status, errors FROM collection_runs WHERE status != 'ok'"):
        notify(con, now.isoformat(), "warning" if r["status"] == "partial" else "error", "collection",
               f"collection run {r['run_id']} was {r['status']}: {', '.join(json.loads(r['errors'] or '[]'))}",
               f"run:{r['run_id']}")
    return {"missed_days": missed}


# ---------- the job ----------

def run_step(steps: dict, name: str, fn):
    try:
        detail = fn()
        steps[name] = {"ok": True, "detail": detail}
    except (Exception, SystemExit) as e:  # noqa: BLE001 - record every failure, never crash the whole job
        steps[name] = {"ok": False, "detail": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-2000:]}


LOCK_PATH = Path("data/.pipeline.lock")
LOCK_STALE_MINUTES = 30


class RunLock:
    """One pipeline run at a time (scheduled task, manual refresh, or a terminal). A lock older than
    30 minutes is treated as left over from a crash and taken over."""

    def __init__(self, path: Path = LOCK_PATH):
        self.path = path
        self.held = False

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            age = (datetime.now().timestamp() - self.path.stat().st_mtime) / 60
            if age < LOCK_STALE_MINUTES:
                raise RuntimeError(f"another pipeline run started {age:.0f} min ago and is still running")
            self.path.unlink(missing_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"{os.getpid()} {datetime.now(timezone.utc).isoformat()}".encode())
        os.close(fd)
        self.held = True
        return self

    def __exit__(self, *exc):
        if self.held:
            self.path.unlink(missing_ok=True)
        return False


def main(argv: list[str]) -> int:
    try:
        with RunLock():
            return _main(argv)
    except RuntimeError as e:
        print(f"SKIP pipeline: {e}")
        return 3


def _main(argv: list[str]) -> int:
    rebuild = "--rebuild" in argv or not DB_PATH.exists()
    if rebuild and DB_PATH.exists():
        DB_PATH.unlink()
    source = os.environ.get("APEX_SOURCE", "laptop")
    steps: dict = {}
    if "--record" in argv:
        import record_live
        run_step(steps, "record", record_live.main)
    if "--etf" in argv:
        run_step(steps, "etf_prices", fetch_etfs)
    now = datetime.now(timezone.utc)
    with open_db() as con:
        def do_ingest():
            out = ingest.ingest_live(con)
            out["cpi_archive"] = ingest.ingest_cpi_archive(con)
            out["etf_rows"] = ingest.ingest_etf_prices(con)
            if rebuild:
                out["settlement_rows"] = settle.ingest_saved(con)
            # Every run: merge decisions saved by any machine (e.g. the cloud's paper trades).
            out["state_rows"] = load_state(con)
            return out
        run_step(steps, "ingest", do_ingest)
        con.commit()
        if "--offline" not in argv:
            run_step(steps, "settle", lambda: {**settle.settle(con, now), **settle.backfill_recent(con, now)})
            con.commit()
        if os.environ.get("APEX_PAPER", "1") != "0":
            run_step(steps, "paper", lambda: paper.run(con, now, fade_model(), nowcast_lookup(con), nowcast_sigma()))
            con.commit()

        def do_research():
            exps = research.run_all(con)
            version = research.code_version()
            for e in exps:
                prev = con.execute("SELECT result FROM experiments WHERE experiment_id = ? ORDER BY run_at DESC "
                                   "LIMIT 1", (e["id"],)).fetchone()
                payload = json.dumps(e, default=float, sort_keys=True)
                if prev and prev["result"] == payload:
                    continue  # same result as last time: don't store a duplicate
                con.execute("INSERT OR IGNORE INTO experiments (experiment_id, run_at, code_version, result) "
                            "VALUES (?,?,?,?)", (e["id"], now.isoformat(), version, payload))
                notify(con, now.isoformat(), "info", "experiment", f"experiment updated: {e['title']} -> {e['verdict']}",
                       f"exp:{e['id']}:{e['verdict']}:{version}")
            return {e["id"]: e["verdict"] for e in exps}
        run_step(steps, "research", do_research)
        run_step(steps, "health", lambda: health(con, now))
        ok = all(s["ok"] for s in steps.values())
        for name, s in steps.items():
            if not s["ok"]:
                notify(con, now.isoformat(), "error", "pipeline", f"pipeline step '{name}' failed: {s['detail']}",
                       f"step:{name}:{now:%Y-%m-%d}")
        con.execute("INSERT OR REPLACE INTO pipeline_runs (run_at, status, steps) VALUES (?,?,?)",
                    (now.isoformat(), "ok" if ok else "error",
                     json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "trace"} for k, v in steps.items()},
                                default=str)))
        con.commit()
        run_step(steps, "save_state", lambda: dump_state(con, source))
        if os.environ.get("APEX_NTFY_TOPIC"):
            import notify_push
            run_step(steps, "push", lambda: notify_push.push_new(con))
            con.commit()
        import export_site
        run_step(steps, "export", lambda: export_site.export(con, now))
    for name, s in steps.items():
        print(f"{'OK ' if s['ok'] else 'ERR'} {name}: {s['detail']}")
        if not s["ok"]:
            print(s.get("trace", ""))
    return 0 if all(s["ok"] for s in steps.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
