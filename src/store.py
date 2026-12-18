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


# Tables that hold decisions made live (and so can't be re-derived from raw files later).
# They're dumped after every run to data/state/<table>_<source>.json and reloaded on a rebuild.
STATE_TABLES = {
    "paper_trades": ["strategy", "ticker", "event_ticker", "side", "quantity", "entry_price", "entry_fee",
                     "decided_at", "logged_at", "est_prob", "reasoning", "exit_price", "exit_fee", "exit_at",
                     "exit_reason"],
    "experiments": ["experiment_id", "run_at", "code_version", "result"],
    "pipeline_runs": ["run_at", "status", "steps"],
    "notifications": ["created_at", "level", "kind", "message", "dedupe_key"],
}
STATE_DIR = Path("data/state")


def dump_state(con: sqlite3.Connection, source: str, state_dir: Path = STATE_DIR) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    for table, cols in STATE_TABLES.items():
        data = [dict(zip(cols, r)) for r in con.execute(f"SELECT {', '.join(cols)} FROM {table}")]
        tmp = state_dir / f"{table}_{source}.json.tmp"
        tmp.write_text(json.dumps(data, sort_keys=True, indent=0), encoding="utf-8")
        tmp.replace(state_dir / f"{table}_{source}.json")  # atomic: a crash can't leave half a file


def load_state(con: sqlite3.Connection, state_dir: Path = STATE_DIR) -> dict:
    """Merge every source's dump. Paper trades keep the one-open-position-per-contract rule."""
    loaded = {}
    for table, cols in STATE_TABLES.items():
        n = 0
        records = []
        for path in sorted(state_dir.glob(f"{table}_*.json")):
            records += json.loads(path.read_text(encoding="utf-8"))
        if table == "paper_trades":
            records.sort(key=lambda r: (r["decided_at"], r["logged_at"]))
        for r in records:
            if table == "paper_trades":
                clash = con.execute(
                    "SELECT 1 FROM paper_trades WHERE strategy=? AND ticker=? AND decided_at < ? "
                    "AND (exit_at IS NULL OR exit_at > ?) AND decided_at != ?",
                    (r["strategy"], r["ticker"], r["decided_at"], r["decided_at"], r["decided_at"])).fetchone()
                if clash:
                    continue  # a second machine opened the same position: keep the first
            if table == "notifications":
                dup = con.execute("SELECT 1 FROM notifications WHERE created_at=? AND message=?",
                                  (r["created_at"], r["message"])).fetchone()
                if dup:
                    continue
            cur = con.execute(f"INSERT OR IGNORE INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                              [r.get(c) for c in cols])
            n += cur.rowcount
            if table == "paper_trades" and cur.rowcount == 0 and r.get("exit_at"):
                con.execute("UPDATE paper_trades SET exit_price=?, exit_fee=?, exit_at=?, exit_reason=? "
                            "WHERE strategy=? AND ticker=? AND decided_at=? AND exit_at IS NULL",
                            (r["exit_price"], r["exit_fee"], r["exit_at"], r["exit_reason"], r["strategy"],
                             r["ticker"], r["decided_at"]))
        loaded[table] = n
    return loaded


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
