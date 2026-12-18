"""Load raw recorder files into the database. Safe to run any number of times.

- data/live/<day>/<SERIES>_<stamp>.json   -> markets + market_snapshots
- data/live/<day>/nowcast_<stamp>.json    -> nowcasts
- data/live/<day>/run_<stamp>.json        -> collection_runs (older runs without one are inferred)
- data/raw/kalshi/KXCPI_historical_*.json -> markets (settled CPI archive, with released values)
- data/raw/etf/etf_prices_*.csv           -> etf_prices

Duplicates are impossible by construction: every table has a natural unique key and
inserts use INSERT OR IGNORE (or an upsert that only fills in missing settlement info).
"""

import csv
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from record_live import SERIES
from store import open_db

LIVE_DIR = Path("data/live")
KALSHI_RAW = Path("data/raw/kalshi")
ETF_RAW = Path("data/raw/etf")
FILE_RE = re.compile(r"^(?P<kind>[A-Z][A-Z0-9]*|nowcast|run)_(?P<stamp>\d{8}T\d{6}Z)\.json$")


def _f(x) -> float | None:
    if x in (None, ""):
        return None
    return float(x)


# Kalshi renamed its series around late 2024 (CPI -> KXCPI and so on). Store one family name.
SERIES_ALIASES = {"CPI": "KXCPI", "CPICORE": "KXCPICORE", "FED": "KXFED", "FEDDECISION": "KXFEDDECISION",
                  "PAYROLLS": "KXPAYROLLS", "PROLLS": "KXPAYROLLS", "U3": "KXU3"}


def series_of(event_ticker: str) -> str:
    prefix = event_ticker.split("-")[0]
    return SERIES_ALIASES.get(prefix, prefix)


def upsert_market(con: sqlite3.Connection, m: dict) -> None:
    result = m.get("result") if m.get("result") in ("yes", "no") else None
    con.execute(
        """INSERT INTO markets (ticker, event_ticker, series, title, subtitle, strike_type, floor_strike,
                                cap_strike, close_time, result, settled_value)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(ticker) DO UPDATE SET
             close_time = excluded.close_time,
             result = COALESCE(markets.result, excluded.result),
             settled_value = COALESCE(markets.settled_value, excluded.settled_value)""",
        (m["ticker"], m["event_ticker"], series_of(m["event_ticker"]), m.get("title"), m.get("yes_sub_title"),
         m.get("strike_type"), _f(m.get("floor_strike")), _f(m.get("cap_strike")), m.get("close_time"),
         result, (m.get("expiration_value") or None) if result else None))


def ingest_series_file(con: sqlite3.Connection, path: Path) -> int:
    body = json.loads(path.read_text(encoding="utf-8"))
    at = body["recorded_at"]
    n = 0
    for m in body["markets"]:
        upsert_market(con, m)
        cur = con.execute(
            """INSERT OR IGNORE INTO market_snapshots
               (ticker, recorded_at, yes_bid, yes_ask, yes_bid_size, yes_ask_size, last_price, volume, open_interest)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (m["ticker"], at, _f(m.get("yes_bid_dollars")), _f(m.get("yes_ask_dollars")),
             _f(m.get("yes_bid_size_fp")), _f(m.get("yes_ask_size_fp")), _f(m.get("last_price_dollars")),
             _f(m.get("volume_fp")), _f(m.get("open_interest_fp"))))
        n += cur.rowcount
    return n


def ingest_nowcast_file(con: sqlite3.Connection, path: Path) -> int:
    body = json.loads(path.read_text(encoding="utf-8"))
    n = 0
    for month, v in body["nowcasts"].items():
        cur = con.execute(
            "INSERT OR IGNORE INTO nowcasts (target_month, recorded_at, cpi, core_cpi, as_of_label) VALUES (?,?,?,?,?)",
            (month, body["recorded_at"], v.get("cpi"), v.get("core_cpi"), v.get("cpi_label")))
        n += cur.rowcount
    return n


def ingest_run_file(con: sqlite3.Connection, path: Path) -> int:
    b = json.loads(path.read_text(encoding="utf-8"))
    cur = con.execute(
        """INSERT INTO collection_runs (run_id, recorded_at, source, status, counts, errors) VALUES (?,?,?,?,?,?)
           ON CONFLICT(run_id) DO UPDATE SET source=excluded.source, status=excluded.status,
             counts=excluded.counts, errors=excluded.errors""",
        (b["run_id"], b["recorded_at"], b.get("source"), b["status"], json.dumps(b.get("counts", {})),
         json.dumps(b.get("errors", []))))
    return cur.rowcount


def infer_runs(con: sqlite3.Connection, day_dir: Path) -> None:
    """Runs from before run manifests existed: rebuild what we can from the files present."""
    stamps: dict[str, dict] = {}
    for p in day_dir.glob("*.json"):
        m = FILE_RE.match(p.name)
        if m:
            stamps.setdefault(m["stamp"], {})[m["kind"]] = p
    known = {r[0] for r in con.execute("SELECT run_id FROM collection_runs")}
    for stamp, files in stamps.items():
        if "run" in files or stamp in known:
            continue
        counts = {}
        recorded_at = None
        for kind, p in files.items():
            body = json.loads(p.read_text(encoding="utf-8"))
            recorded_at = body.get("recorded_at", recorded_at)
            counts[kind if kind != "nowcast" else "nowcast months"] = (
                body.get("count") if kind != "nowcast" else len(body.get("nowcasts", {})))
        missing = [s for s in list(SERIES) + ["nowcast"] if s not in files]
        status = "ok" if not missing else "partial"
        con.execute(
            "INSERT OR IGNORE INTO collection_runs (run_id, recorded_at, source, status, counts, errors) "
            "VALUES (?,?,?,?,?,?)",
            (stamp, recorded_at, "unknown", status, json.dumps(counts),
             json.dumps([f"{s}: no file saved" for s in missing])))


def ingest_cpi_archive(con: sqlite3.Connection) -> int:
    files = sorted(KALSHI_RAW.glob("KXCPI_historical_*.json"))
    if not files:
        return 0
    markets = json.loads(files[-1].read_text(encoding="utf-8"))["markets"]
    for m in markets:
        upsert_market(con, m)
    return len(markets)


def ingest_etf_prices(con: sqlite3.Connection) -> int:
    files = sorted(ETF_RAW.glob("etf_prices_*.csv"))
    if not files:
        return 0
    n = 0
    with files[-1].open(encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        symbols = header[1:]
        batch = []
        for row in reader:
            for sym, val in zip(symbols, row[1:]):
                if val:
                    batch.append((row[0][:10], sym, float(val)))
        # Adjusted closes get restated when a dividend is paid, so the newest file wins.
        cur = con.executemany("INSERT OR REPLACE INTO etf_prices (date, symbol, close) VALUES (?,?,?)", batch)
        n = cur.rowcount
    return n


def already_ingested(con: sqlite3.Connection, path: Path) -> bool:
    row = con.execute("SELECT size FROM ingested_files WHERE path = ?", (path.as_posix(),)).fetchone()
    return row is not None and row["size"] == path.stat().st_size


def mark_ingested(con: sqlite3.Connection, path: Path) -> None:
    con.execute("INSERT OR REPLACE INTO ingested_files (path, size, ingested_at) VALUES (?,?,?)",
                (path.as_posix(), path.stat().st_size, datetime.now(timezone.utc).isoformat()))


def ingest_live(con: sqlite3.Connection, live_dir: Path = LIVE_DIR) -> dict:
    added = {"snapshots": 0, "nowcasts": 0, "runs": 0, "files": 0}
    if not live_dir.exists():
        return added
    for day_dir in sorted(p for p in live_dir.iterdir() if p.is_dir()):
        for p in sorted(day_dir.glob("*.json")):
            m = FILE_RE.match(p.name)
            if not m or already_ingested(con, p):
                continue
            kind = m["kind"]
            if kind == "run":
                added["runs"] += ingest_run_file(con, p)
            elif kind == "nowcast":
                added["nowcasts"] += ingest_nowcast_file(con, p)
            else:
                added["snapshots"] += ingest_series_file(con, p)
            mark_ingested(con, p)
            added["files"] += 1
        infer_runs(con, day_dir)
    return added


def main() -> None:
    with open_db() as con:
        added = ingest_live(con)
        added["cpi archive markets"] = ingest_cpi_archive(con)
        added["etf price rows"] = ingest_etf_prices(con)
    print(f"ingest: {added}")


if __name__ == "__main__":
    main()
