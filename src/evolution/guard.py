"""Hard limits the Evolution Engine cannot talk itself out of.

1. The locked CPI holdout. Historical Kalshi CPI events closing on or after 2025-09-01 were set
   aside on 2026-12-18 and have never been used to choose anything. The engine refuses any row
   from them: `assert_no_holdout` raises, and the diagnostics re-check it every cycle. There is no
   unlock switch in code; opening the holdout is a one-time, human decision (docs/decisions.md).
2. Forward data. Live recordings from FORWARD_START on are a separate, newer evaluation period.
   A model may be scored on a forward snapshot only if the model was frozen before that snapshot
   was recorded, so the score is a genuine out-of-sample result.
3. Compute limits: a wall-clock budget per cycle, a cap on experiments per cycle and on bootstrap
   draws, and polite caps on outside requests.
4. One cycle at a time, and never while the daily pipeline is running.
"""

import os
import time
from datetime import datetime, timezone
from pathlib import Path

HOLDOUT_START = datetime.fromisoformat("2025-09-01T00:00:00+00:00")
FORWARD_START = datetime.fromisoformat("2026-12-18T00:00:00+00:00")

LIMITS = {
    "cycle_seconds": 30 * 60,      # whole cycle, wall clock
    "max_experiments": 8,           # challenger evaluations per cycle
    "bootstrap_draws": 2000,
    "max_ideas": 25,
    "outside_requests": 6,          # paper searches per cycle (arXiv, free, no key)
    "outside_request_gap_s": 5.0,   # arXiv asks for >= 3 s between calls; be gentler
    "test_timeout_s": 15 * 60,
}


class HoldoutViolation(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


def _as_dt(v) -> datetime:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def is_holdout(close_time) -> bool:
    return _as_dt(close_time) >= HOLDOUT_START


def assert_no_holdout(rows: list[dict], key: str = "close_time") -> None:
    bad = [r for r in rows if is_holdout(r[key])]
    if bad:
        raise HoldoutViolation(f"{len(bad)} rows from the locked CPI holdout (first: {bad[0].get('ticker')})")


def assert_frozen_before(frozen_at, recorded_at) -> None:
    if _as_dt(recorded_at) <= _as_dt(frozen_at):
        raise HoldoutViolation(f"forward row recorded {recorded_at} is not after the model froze at {frozen_at}")


class Budget:
    def __init__(self, seconds: float = LIMITS["cycle_seconds"]):
        self.start = time.monotonic()
        self.seconds = seconds

    def elapsed(self) -> float:
        return time.monotonic() - self.start

    def left(self) -> float:
        return self.seconds - self.elapsed()

    def check(self, what: str) -> None:
        if self.left() <= 0:
            raise BudgetExceeded(f"cycle time budget ({self.seconds / 60:.0f} min) used up before: {what}")


class CycleLock:
    """One evolution cycle at a time. Refuses to start while the daily pipeline holds its lock, so the
    7 AM recorder and the paper portfolios are never competing with research for the database."""

    def __init__(self, path: Path = Path("data/.evolution.lock"), pipeline_lock: Path = Path("data/.pipeline.lock"),
                 stale_minutes: int = 90):
        self.path, self.pipeline_lock, self.stale = path, pipeline_lock, stale_minutes
        self.held = False

    def __enter__(self):
        if self.pipeline_lock.exists():
            age = (time.time() - self.pipeline_lock.stat().st_mtime) / 60
            if age < 30:
                raise RuntimeError("the daily pipeline is running; try again in a few minutes")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            age = (time.time() - self.path.stat().st_mtime) / 60
            if age < self.stale:
                raise RuntimeError(f"another evolution cycle started {age:.0f} min ago and is still running")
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
