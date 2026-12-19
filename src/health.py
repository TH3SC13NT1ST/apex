"""Server health check and phone alerts (runs every 10 minutes on the cloud server).

    python src/health.py                          check, alert on changes, write logs/health.json
    python src/health.py --heartbeat FILE         also write a heartbeat for the hourly data sync
    python src/health.py --notify TITLE MESSAGE   send one ntfy message (used by the weekly job)

Checks: the recorder's last good pass (under 5 minutes), today's daily run (after 7:45 AM Central),
the last push to the private data repository (under 3 hours), free disk space, and that no APEX
service is in a failed state. An alert goes to ntfy (APEX_NTFY_TOPIC) only when a check changes
between ok and failing, so a long outage sends one message, plus one when it recovers. Only the
check's short text is sent, never market or trade data. Without APEX_NTFY_TOPIC nothing is sent.
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
STATE = LOGS / "health_state.json"
CENTRAL = ZoneInfo("America/Chicago")
UNITS = ("apex-recorder", "apex-dashboard", "apex-daily", "apex-weekly", "apex-sync", "apex-release", "apex-backup")


def _age_minutes(iso: str | None, now: datetime) -> float | None:
    if not iso:
        return None
    t = datetime.fromisoformat(iso)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (now - t).total_seconds() / 60


def check_recorder(now: datetime, data: Path = DATA) -> tuple[bool, str]:
    try:
        st = json.loads((data / "stream" / "status.json").read_text())
    except (OSError, ValueError):
        return False, "recorder has no status file"
    age = _age_minutes(st.get("last_ok"), now)
    if age is None or age > 5:
        return False, f"recorder's last good pass was {'never' if age is None else f'{age:.0f} min ago'}"
    return True, f"recorder ok, {st.get('markets', 0)} markets"


def check_daily(now: datetime, logs: Path = LOGS) -> tuple[bool, str]:
    local = now.astimezone(CENTRAL)
    if local.hour * 60 + local.minute < 7 * 60 + 45:
        return True, "daily run not due yet"
    try:
        last = json.loads((logs / "daily_last.json").read_text())
    except (OSError, ValueError):
        return False, "no daily run recorded"
    if last.get("date") != local.date().isoformat():
        return False, f"today's 7:00 AM daily run hasn't happened (last: {last.get('date')})"
    if last.get("exit") not in (0, 3):
        return False, f"today's daily run failed (exit {last.get('exit')})"
    return True, "daily run ok"


def check_sync(now: datetime, data: Path = DATA) -> tuple[bool, str]:
    try:
        out = subprocess.run(["git", "-C", str(data), "log", "-1", "--format=%ct", "@{u}"],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        pushed = datetime.fromtimestamp(int(out), timezone.utc)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False, "can't read the data repository's last push"
    hours = (now - pushed).total_seconds() / 3600
    if hours > 3:
        return False, f"last push to the data repository was {hours:.1f} h ago"
    return True, "data sync ok"


def check_disk(path: Path = ROOT) -> tuple[bool, str]:
    u = shutil.disk_usage(path)
    pct = 100 * u.used / u.total
    return pct < 85, f"disk {pct:.0f}% full"


def check_units(run=subprocess.run) -> tuple[bool, str]:
    try:
        failed = [u for u in UNITS
                  if run(["systemctl", "is-failed", "--quiet", u], timeout=10).returncode == 0]
    except (OSError, subprocess.SubprocessError):
        return True, "systemctl unavailable"
    return (not failed), ("services ok" if not failed else "failed: " + ", ".join(failed))


def run_checks(now: datetime) -> dict:
    return {"recorder": check_recorder(now), "daily": check_daily(now), "sync": check_sync(now),
            "disk": check_disk(), "services": check_units()}


def notify(title: str, message: str, priority: str = "default", post=requests.post) -> bool:
    topic = os.environ.get("APEX_NTFY_TOPIC")
    if not topic:
        return False
    try:
        post(f"https://ntfy.sh/{topic}", data=message.encode("utf-8"), timeout=15,
             headers={"Title": title, "Priority": priority, "Tags": "apex"})
        return True
    except requests.RequestException:
        return False


def transitions(prev: dict, results: dict) -> list[tuple[str, bool, str]]:
    """Checks whose ok/failing state changed since the last run (a first failure counts)."""
    out = []
    for name, (ok, text) in results.items():
        was = prev.get(name, True)
        if ok != was:
            out.append((name, ok, text))
    return out


def main(argv: list[str]) -> int:
    if argv[:1] == ["--notify"] and len(argv) >= 3:
        notify(f"APEX: {argv[1]}", argv[2])
        return 0
    now = datetime.now(timezone.utc)
    results = run_checks(now)
    LOGS.mkdir(exist_ok=True)
    try:
        prev = json.loads(STATE.read_text())
    except (OSError, ValueError):
        prev = {}
    for name, ok, text in transitions(prev, results):
        if ok:
            notify("APEX recovered", f"{name}: {text}")
        else:
            notify("APEX problem", f"{name}: {text}", priority="high")
    STATE.write_text(json.dumps({k: ok for k, (ok, _) in results.items()}))
    report = {"checked": now.isoformat(timespec="seconds"),
              "checks": {k: {"ok": ok, "detail": text} for k, (ok, text) in results.items()}}
    (LOGS / "health.json").write_text(json.dumps(report, indent=1))
    if argv[:1] == ["--heartbeat"] and len(argv) >= 2:
        hb = Path(argv[1])
        hb.parent.mkdir(parents=True, exist_ok=True)
        hb.write_text(json.dumps(report, indent=1) + "\n")
    return 0 if all(ok for ok, _ in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
