"""Find out how recorded markets settled (read-only public GETs, no account).

Two jobs:
1. For every recorded market whose close time has passed and that has no result yet,
   ask Kalshi for its event and store the result and released value.
2. Pull each series' recently settled markets, so the dashboard can chart the actual
   released numbers (CPI prints, payrolls, unemployment, Fed decisions) next to prices.

Raw responses are saved under data/raw/kalshi/settled/ before anything is written to the
database, the same never-edit rule as the rest of the raw data.
"""

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from ingest import upsert_market
from record_live import BASE_URL, SERIES
from store import open_db, notify

RAW_DIR = Path("data/raw/kalshi/settled")


def get_markets(params: dict, endpoint: str = "/markets", get=requests.get, sleep=time.sleep) -> list[dict]:
    out, cursor = [], None
    while True:
        q = {**params, "limit": 1000}
        if cursor:
            q["cursor"] = cursor
        resp = get(f"{BASE_URL}{endpoint}", params=q, timeout=30)
        resp.raise_for_status()
        body = resp.json()
        page = body.get("markets", [])
        out.extend(page)
        cursor = body.get("cursor")
        if not cursor or not page:
            return out
        sleep(0.2)


def due_events(con, now: datetime) -> list[str]:
    """Events with at least one recorded market that closed but has no result."""
    rows = con.execute(
        """SELECT DISTINCT m.event_ticker FROM markets m
           WHERE m.result IS NULL AND m.close_time IS NOT NULL AND m.close_time < ?
             AND EXISTS (SELECT 1 FROM market_snapshots s WHERE s.ticker = m.ticker)""",
        (now.strftime("%Y-%m-%dT%H:%M:%SZ"),)).fetchall()
    return [r[0] for r in rows]


def save_raw(name: str, markets: list[dict], now: datetime) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"{name}_{now:%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps({"fetched_at": now.isoformat(), "markets": markets}), encoding="utf-8")
    return path


def changed(name: str, markets: list[dict]) -> bool:
    """True unless the newest saved file for `name` holds exactly these settled results already."""
    files = sorted(RAW_DIR.glob(f"{name}_*.json"))
    if not files:
        return True
    old = json.loads(files[-1].read_text(encoding="utf-8"))["markets"]
    key = lambda ms: sorted((m["ticker"], m.get("result"), m.get("expiration_value")) for m in ms)  # noqa: E731
    return key(old) != key(markets)


def settle(con, now: datetime | None = None, get=requests.get, sleep=time.sleep, save=True) -> dict:
    now = now or datetime.now(timezone.utc)
    settled, errors = 0, []
    for event in due_events(con, now):
        try:
            markets = get_markets({"event_ticker": event}, get=get, sleep=sleep)
            if not markets:
                markets = get_markets({"event_ticker": event}, "/historical/markets", get=get, sleep=sleep)
        except requests.RequestException as e:
            errors.append(f"{event}: {e}")
            continue
        if save and markets:
            save_raw(event, markets, now)
        for m in markets:
            if m.get("result") in ("yes", "no"):
                before = con.execute("SELECT result FROM markets WHERE ticker = ?", (m["ticker"],)).fetchone()
                upsert_market(con, m)
                if before is not None and before["result"] is None:
                    settled += 1
        con.execute("UPDATE markets SET settled_checked = ? WHERE event_ticker = ?", (now.isoformat(), event))
    return {"newly_settled": settled, "errors": errors}


def backfill_recent(con, now: datetime | None = None, get=requests.get, sleep=time.sleep, save=True) -> dict:
    """Recently settled markets in each series (the live endpoint keeps a few months of them)."""
    now = now or datetime.now(timezone.utc)
    counts, errors = {}, []
    for series in SERIES:
        try:
            markets = get_markets({"series_ticker": series, "status": "settled"}, get=get, sleep=sleep)
        except requests.RequestException as e:
            errors.append(f"{series}: {e}")
            continue
        if save and markets and changed(f"{series}_recent", markets):
            save_raw(f"{series}_recent", markets, now)
        for m in markets:
            upsert_market(con, m)
        counts[series] = len(markets)
    return {"counts": counts, "errors": errors}


def backfill_history(con, now: datetime | None = None, get=requests.get, sleep=time.sleep) -> dict:
    """One-off: the archived (older) settled markets of each series, for long released-value charts."""
    now = now or datetime.now(timezone.utc)
    counts = {}
    for series in SERIES:
        markets = get_markets({"series_ticker": series}, "/historical/markets", get=get, sleep=sleep)
        if markets:
            save_raw(f"{series}_historical", markets, now)
        for m in markets:
            upsert_market(con, m)
        counts[series] = len(markets)
    return counts


def ingest_saved(con) -> int:
    """Re-load every saved settlement file (used when the database is rebuilt from raw data)."""
    n = 0
    for path in sorted(RAW_DIR.glob("*.json")):
        for m in json.loads(path.read_text(encoding="utf-8"))["markets"]:
            upsert_market(con, m)
            n += 1
    return n


def main() -> None:
    import sys
    now = datetime.now(timezone.utc)
    with open_db() as con:
        if "--history" in sys.argv:
            print(f"historical settled markets per series: {backfill_history(con, now)}")
        s = settle(con, now)
        b = backfill_recent(con, now)
        for e in s["errors"] + b["errors"]:
            notify(con, now.isoformat(), "warning", "collection", f"settlement check failed: {e}",
                   f"settle:{now:%Y-%m-%d}:{e[:60]}")
    print(f"settle: {s['newly_settled']} newly settled, recent settled per series {b['counts']}, "
          f"errors {s['errors'] + b['errors']}")


if __name__ == "__main__":
    main()
