"""The research database: one SQLite file that every dashboard number comes from.

Raw files in data/raw and data/live stay the source of truth and are never edited.
This database is rebuilt from them (or appended to) by ingest.py, and unique keys make
every insert idempotent: loading the same file twice adds nothing.
"""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path("data/apex.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS markets (
    ticker          TEXT PRIMARY KEY,
    event_ticker    TEXT NOT NULL,
    series          TEXT NOT NULL,
    title           TEXT,
    subtitle        TEXT,
    strike_type     TEXT,
    floor_strike    REAL,
    cap_strike      REAL,
    close_time      TEXT,
    result          TEXT,            -- 'yes' / 'no' once settled, else NULL
    settled_value   TEXT,            -- Kalshi's expiration_value (e.g. the CPI print)
    settled_checked TEXT             -- last time we asked Kalshi about settlement
);
CREATE INDEX IF NOT EXISTS idx_markets_event ON markets(event_ticker);
CREATE INDEX IF NOT EXISTS idx_markets_series ON markets(series);

CREATE TABLE IF NOT EXISTS market_snapshots (
    ticker        TEXT NOT NULL,
    recorded_at   TEXT NOT NULL,     -- UTC ISO time the recorder saw this quote
    yes_bid       REAL,
    yes_ask       REAL,
    yes_bid_size  REAL,
    yes_ask_size  REAL,
    last_price    REAL,
    volume        REAL,
    open_interest REAL,
    PRIMARY KEY (ticker, recorded_at)
);
CREATE INDEX IF NOT EXISTS idx_snap_time ON market_snapshots(recorded_at);

CREATE TABLE IF NOT EXISTS nowcasts (
    target_month  TEXT NOT NULL,     -- 'YYYY-MM'
    recorded_at   TEXT NOT NULL,
    cpi           REAL,
    core_cpi      REAL,
    as_of_label   TEXT,              -- Cleveland Fed's own date label for the value
    PRIMARY KEY (target_month, recorded_at)
);

CREATE TABLE IF NOT EXISTS etf_prices (
    date    TEXT NOT NULL,
    symbol  TEXT NOT NULL,
    close   REAL NOT NULL,           -- adjusted close
    PRIMARY KEY (date, symbol)
);

CREATE TABLE IF NOT EXISTS collection_runs (
    run_id       TEXT PRIMARY KEY,   -- the recorder's UTC stamp, e.g. 20261218T060012Z
    recorded_at  TEXT NOT NULL,
    source       TEXT,               -- 'laptop', 'cloud', or 'unknown' for old runs
    status       TEXT NOT NULL,      -- 'ok', 'partial', 'failed'
    counts       TEXT,               -- JSON {series: n}
    errors       TEXT                -- JSON [message, ...]
);

CREATE TABLE IF NOT EXISTS paper_trades (
    trade_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy      TEXT NOT NULL,
    ticker        TEXT NOT NULL,
    event_ticker  TEXT,
    side          TEXT NOT NULL,     -- 'yes'/'no' for Kalshi, 'long' for ETFs
    quantity      REAL NOT NULL,
    entry_price   REAL NOT NULL,     -- per unit, before fees
    entry_fee     REAL NOT NULL,
    decided_at    TEXT NOT NULL,     -- time of the data the decision used
    logged_at     TEXT NOT NULL,     -- wall-clock time the trade was written
    est_prob      REAL,
    reasoning     TEXT NOT NULL,
    exit_price    REAL,
    exit_fee      REAL,
    exit_at       TEXT,
    exit_reason   TEXT,
    UNIQUE (strategy, ticker, decided_at)
);

CREATE TABLE IF NOT EXISTS experiments (
    experiment_id TEXT NOT NULL,
    run_at        TEXT NOT NULL,
    code_version  TEXT,
    result        TEXT NOT NULL,     -- JSON
    PRIMARY KEY (experiment_id, run_at)
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_at   TEXT PRIMARY KEY,
    status   TEXT NOT NULL,          -- 'ok' or 'error'
    steps    TEXT NOT NULL           -- JSON {step: {"ok": bool, "detail": ...}}
);

CREATE TABLE IF NOT EXISTS ingested_files (
    path        TEXT PRIMARY KEY,
    size        INTEGER NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    level      TEXT NOT NULL,        -- 'info', 'warning', 'error'
    kind       TEXT NOT NULL,        -- 'collection', 'experiment', 'paper', 'pipeline'
    message    TEXT NOT NULL,
    dedupe_key TEXT UNIQUE
);
"""


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    return con


@contextmanager
def open_db(path: Path | str = DB_PATH):
    con = connect(path)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def notify(con: sqlite3.Connection, created_at: str, level: str, kind: str, message: str,
           dedupe_key: str | None = None) -> bool:
    """Add a notification once. Returns True if it was new."""
    cur = con.execute(
        "INSERT OR IGNORE INTO notifications (created_at, level, kind, message, dedupe_key) VALUES (?,?,?,?,?)",
        (created_at, level, kind, message, dedupe_key))
    return cur.rowcount == 1


def rows(con: sqlite3.Connection, sql: str, params=()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, params)]


def as_json(value) -> str:
    return json.dumps(value, sort_keys=True, default=str)
