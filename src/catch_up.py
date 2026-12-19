"""Decide whether the daily run was missed (used at sign-in by scripts\\catch_up.cmd).

Exit code 1 means "run it now": it is past 7:00 AM Central and no pipeline run has happened
since today's 7:00 AM. Exit code 0 means nothing to do. Read-only.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo("America/Chicago")
RUNS = Path(__file__).resolve().parent.parent / "data" / "state" / "pipeline_runs_laptop.json"


def missed(now: datetime, runs: list[dict]) -> bool:
    local = now.astimezone(CENTRAL)
    due = datetime.combine(local.date(), time(7, 0), CENTRAL)
    if local < due:
        return False
    return not any(datetime.fromisoformat(r["run_at"]) >= due for r in runs)


def main() -> int:
    try:
        runs = json.loads(RUNS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        runs = []
    return 1 if missed(datetime.now(timezone.utc), runs) else 0


if __name__ == "__main__":
    sys.exit(main())
