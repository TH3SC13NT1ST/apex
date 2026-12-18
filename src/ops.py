"""Operational facts for the dashboard's operations center: schedule, data freshness, storage, backups.

Everything here is read-only and best effort: if a fact can't be determined (for example the
Windows task scheduler on a cloud runner), it is reported as unknown rather than guessed.
"""

import os
import subprocess
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

DATA_DIR = Path("data")
CENTRAL = ZoneInfo("America/Chicago")
TASK_NAME = "APEX record live Kalshi prices"
SCHEDULE_LOCAL = time(7, 0)  # 7:00 AM Central, as registered in Task Scheduler


def nominal_next_run(now: datetime) -> datetime:
    """Next 7:00 AM Central after `now` (the schedule as designed, ignoring whether the laptop is on)."""
    local = now.astimezone(CENTRAL)
    run = datetime.combine(local.date(), SCHEDULE_LOCAL, tzinfo=CENTRAL)
    if run <= local:
        run = datetime.combine(local.date() + timedelta(days=1), SCHEDULE_LOCAL, tzinfo=CENTRAL)
    return run.astimezone(timezone.utc)


def parse_schtasks(text: str) -> dict:
    """Pull the fields we show out of `schtasks /query /fo LIST /v` output."""
    out = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if k in ("Next Run Time", "Last Run Time", "Last Result", "Status", "Logon Mode"):
            out[k] = v
    return out


def scheduler_status(now: datetime) -> dict:
    """The Windows scheduled task's state if this machine has it, else the nominal schedule only."""
    info = {"task": TASK_NAME, "time_local": "07:00", "timezone": "America/Chicago",
            "nominal_next_run": nominal_next_run(now).isoformat(), "catch_up_if_missed": None,
            "registered": None, "detail": {}}
    if os.name != "nt":
        info["registered"] = None  # can't tell from a non-Windows runner
        return info
    try:
        r = subprocess.run(["schtasks", "/query", "/tn", TASK_NAME, "/fo", "LIST", "/v"],
                           capture_output=True, text=True, timeout=10)
        if r.returncode != 0:
            info["registered"] = False
            return info
        info["registered"] = True
        info["detail"] = parse_schtasks(r.stdout)
        x = subprocess.run(["schtasks", "/query", "/tn", TASK_NAME, "/xml"], capture_output=True, text=True, timeout=10)
        if x.returncode == 0:
            info["catch_up_if_missed"] = "<StartWhenAvailable>true</StartWhenAvailable>" in x.stdout
    except (OSError, subprocess.SubprocessError):
        info["registered"] = None
    return info


def _tree(path: Path) -> dict:
    files = [p for p in path.rglob("*") if p.is_file()] if path.exists() else []
    return {"files": len(files), "bytes": sum(p.stat().st_size for p in files)}


def storage_status(data_dir: Path = DATA_DIR) -> dict:
    db = data_dir / "apex.db"
    state = []
    for p in sorted((data_dir / "state").glob("*.json")) if (data_dir / "state").exists() else []:
        state.append({"file": p.name, "bytes": p.stat().st_size,
                      "modified": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat()})
    backup = {"git_repo": (data_dir / ".git").exists(), "last_commit": None, "remote": None}
    if backup["git_repo"]:
        try:
            r = subprocess.run(["git", "-C", str(data_dir), "log", "-1", "--format=%cI"], capture_output=True,
                               text=True, timeout=10)
            backup["last_commit"] = r.stdout.strip() or None
            r = subprocess.run(["git", "-C", str(data_dir), "remote"], capture_output=True, text=True, timeout=10)
            backup["remote"] = bool(r.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    return {"database_bytes": db.stat().st_size if db.exists() else 0,
            "raw": _tree(data_dir / "raw"), "live": _tree(data_dir / "live"), "state": state, "backup": backup}


def freshness(con) -> dict:
    """Latest timestamp of each dataset. Every one of them is a recorded snapshot, never a live feed."""
    one = lambda q: con.execute(q).fetchone()[0]  # noqa: E731
    return {
        "kalshi_quotes": {"latest": one("SELECT MAX(recorded_at) FROM market_snapshots"), "cadence": "daily snapshot",
                          "source": "Kalshi public API (read-only)"},
        "cpi_nowcast": {"latest": one("SELECT MAX(recorded_at) FROM nowcasts"), "cadence": "daily snapshot",
                        "source": "Cleveland Fed inflation nowcast"},
        "etf_closes": {"latest": one("SELECT MAX(date) FROM etf_prices"), "cadence": "daily close",
                       "source": "Yahoo Finance adjusted closes"},
        "settlements": {"latest": one("SELECT MAX(close_time) FROM markets WHERE result IS NOT NULL"),
                        "cadence": "checked each run", "source": "Kalshi settled markets (latest settled close)"},
    }
