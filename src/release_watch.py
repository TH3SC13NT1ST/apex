"""Record pre-close quotes every few minutes before each CPI, jobs and Fed market closes.

Kalshi closes these markets just before the number comes out (CPI and jobs at 8:29 AM ET,
Fed decisions 5 minutes before 2 PM ET), so the last two hours are when prices react to final
information. Kalshi's history keeps only trade prices, not the bid/ask a trader would really pay,
so this saves the full quotes of the events that are about to close, every few minutes.

It is research data only: it never trades and the paper engine does not read it (paper trading
stays on the 7:00 AM daily check). Files go to data/raw/release_windows/<day>/, apart from the
daily recordings, so they don't count as collection runs. Run every 5 minutes by the task
"APEX release-window recording"; outside a window it does nothing. Public GET requests only.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from record_live import BASE_URL, SERIES

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "apex.db"
OUT_DIR = ROOT / "data" / "raw" / "release_windows"
LOG = ROOT / "logs" / "release_watch.log"
WINDOW = timedelta(hours=2)


def upcoming_closes(db: Path = DB) -> list[tuple[str, str, datetime]]:
    """(series, event_ticker, close time) of every tracked event, from the daily cache (read-only)."""
    if not db.exists():
        return []
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        q = "SELECT series, event_ticker, MIN(close_time) FROM markets WHERE series IN (%s) GROUP BY event_ticker" \
            % ",".join("?" * len(SERIES))
        out = []
        for series, event, close in con.execute(q, list(SERIES)):
            if close:
                out.append((series, event, datetime.fromisoformat(close.replace("Z", "+00:00"))))
        return out
    finally:
        con.close()


def active_events(now: datetime, closes: list[tuple[str, str, datetime]]) -> list[tuple[str, str, datetime]]:
    """Events whose markets close within the next two hours."""
    return sorted((c for c in closes if timedelta(0) < c[2] - now <= WINDOW), key=lambda c: c[1])


def fetch_event(event: str, get=requests.get) -> list[dict]:
    resp = get(f"{BASE_URL}/markets", params={"event_ticker": event, "status": "open", "limit": 1000}, timeout=30)
    resp.raise_for_status()
    return resp.json().get("markets", [])


def record(now: datetime, events: list[tuple[str, str, datetime]], get=requests.get, out_dir: Path = OUT_DIR) -> dict:
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    day = out_dir / now.strftime("%Y-%m-%d")
    day.mkdir(parents=True, exist_ok=True)
    result = {}
    for series, event, close in events:
        try:
            markets = fetch_event(event, get)
        except requests.RequestException as e:
            result[event] = f"failed: {e}"
            continue
        payload = {"source": f"{BASE_URL}/markets", "event_ticker": event, "series_ticker": series,
                   "recorded_at": now.isoformat(), "close_time": close.isoformat(),
                   "minutes_to_close": round((close - now).total_seconds() / 60, 1),
                   "count": len(markets), "markets": markets}
        (day / f"{event}_{stamp}.json").write_text(json.dumps(payload), encoding="utf-8")
        result[event] = len(markets)
    return result


def main() -> int:
    now = datetime.now(timezone.utc)
    events = active_events(now, upcoming_closes())
    if not events:
        return 0
    result = record(now, events)
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{now:%Y-%m-%d %H:%M:%S}Z {json.dumps(result)}\n")
    return 0 if all(isinstance(v, int) for v in result.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
