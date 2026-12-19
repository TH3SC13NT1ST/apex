"""Point-in-time rows for APEX's first forecasting problem: P(a Kalshi CPI bracket resolves YES).

Two periods, never mixed:
- "dev": the historical archive (data/processed/cpi_snapshots.csv), events closing BEFORE the locked
  holdout (2025-09-01). Snapshots 24 h and 1 h before close. Models are developed and walk-forward
  tested here.
- "forward": quotes the daily recorder captured live (data/apex.db) from FORWARD_START on, for KXCPI
  markets that have since settled, taken at most 48 h before close (the range the dev data covers).
  This is the independent confirmation period.

Every feature is something that was known at the snapshot time: the quote itself, the CPI prints
released before it, and the nowcast published before it. Rows from the holdout are dropped the moment
they are read, and `guard.assert_no_holdout` re-checks the result.
"""

import csv
import math
import sqlite3
import statistics
from datetime import datetime
from pathlib import Path

from evolution import guard

SNAPSHOTS = Path("data/processed/cpi_snapshots.csv")
DB_PATH = Path("data/apex.db")
MAX_FORWARD_HOURS = 48


def _logit(p: float) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def finish(r: dict) -> dict:
    """Derived features shared by both periods."""
    r["spread"] = max(r["yes_ask"] - r["yes_bid"], 0.0)
    r["logit_mid"] = _logit(r["mid"])
    r["month"] = r["close_time"][:7]
    return r


def dev_rows(path: Path = SNAPSHOTS) -> list[dict]:
    """Development rows, holdout removed, with the baseline and nowcast features joined in."""
    import baseline
    import nowcast_model

    keep = {}
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if guard.is_holdout(r["close_time"]):
                continue
            keep[(r["ticker"], int(r["horizon_h"]))] = {
                "ticker": r["ticker"], "event_ticker": r["event_ticker"], "close_time": r["close_time"],
                "as_of": r["as_of"], "horizon_h": int(r["horizon_h"]), "yes_bid": float(r["yes_bid"]),
                "yes_ask": float(r["yes_ask"]), "mid": float(r["mid"]), "outcome": int(r["outcome"]),
                "strike": baseline.strike_from_ticker(r["ticker"]), "period": "dev"}
    # The existing research code computes these features (point-in-time) for every row; keep dev rows only.
    for b in baseline.build_rows():
        k = (b["ticker"], b["horizon_h"])
        if k in keep:
            keep[k]["last"], keep[k]["avg12"] = b["last"], b["avg12"]
    for n in nowcast_model.build_rows():
        k = (n["ticker"], n["horizon_h"])
        if k in keep:
            keep[k]["nowcast"] = n["nowcast"]
    rows = [finish(r) for r in keep.values() if "last" in r]
    for r in rows:
        r.setdefault("nowcast", None)
    guard.assert_no_holdout(rows)
    rows.sort(key=lambda r: (r["close_time"], r["ticker"], -r["horizon_h"]))
    return rows


def holdout_events(path: Path = SNAPSHOTS) -> set[str]:
    """Event tickers in the locked holdout (names only; no prices or outcomes are read)."""
    out = set()
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if guard.is_holdout(r["close_time"]):
                out.add(r["event_ticker"])
    return out


def connect_ro(path: Path = DB_PATH) -> sqlite3.Connection:
    """Open the dashboard database read-only: the engine never writes to it."""
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def forward_rows(con: sqlite3.Connection, settled_only: bool = True, exclude_events: set[str] | None = None,
                 series: str = "KXCPI", cpi_features: bool = True) -> list[dict]:
    """Live-recorded quotes of one series from FORWARD_START, within 48 h of close (settled ones by default).
    CPI-only features (last print, 12-month average, nowcast) are added when cpi_features is set."""
    import baseline
    from baseline import forecast, history_before, load_releases, prob_above
    from fetch_candles import latest_markets_file
    import json

    exclude_events = exclude_events or set()
    cond = "AND m.result IN ('yes','no')" if settled_only else ""
    q = f"""SELECT s.ticker, s.recorded_at, s.yes_bid, s.yes_ask, m.event_ticker, m.close_time, m.result
            FROM market_snapshots s JOIN markets m USING (ticker)
            WHERE m.series = ? AND s.recorded_at >= ? AND s.recorded_at < m.close_time
              AND s.yes_bid IS NOT NULL AND s.yes_ask IS NOT NULL AND s.yes_ask > 0 {cond}"""
    raw = [dict(r) for r in con.execute(q, (series, guard.FORWARD_START.isoformat()))]
    if not raw:
        return []
    releases, nowcasts, sigma = [], [], None
    if cpi_features:
        try:
            markets = json.loads(latest_markets_file().read_text(encoding="utf-8"))["markets"]
            releases = load_releases(markets)
        except (OSError, ValueError, KeyError):
            releases = []
        nowcasts = [dict(r) for r in con.execute("SELECT target_month, recorded_at, cpi FROM nowcasts")]
        sigma = _nowcast_sigma()
    out = []
    for r in raw:
        if r["event_ticker"] in exclude_events:
            continue
        rec = datetime.fromisoformat(r["recorded_at"])
        close = datetime.fromisoformat(r["close_time"].replace("Z", "+00:00"))
        hours = (close - rec).total_seconds() / 3600
        if not 0 < hours <= MAX_FORWARD_HOURS:
            continue
        strike, f_last, f_avg, nc = None, None, None, None
        if cpi_features:
            strike = baseline.strike_from_ticker(r["ticker"])
            hist = history_before(releases, rec)
            f_last, f_avg = forecast(hist, "last"), forecast(hist, "avg12")
            month = _target_month(r["event_ticker"])
            known = [n for n in nowcasts if n["target_month"] == month and n["recorded_at"] <= r["recorded_at"]
                     and n["cpi"] is not None]
            nc = max(known, key=lambda n: n["recorded_at"])["cpi"] if known else None
        row = {"ticker": r["ticker"], "event_ticker": r["event_ticker"], "close_time": close.isoformat(),
               "as_of": r["recorded_at"], "horizon_h": 1 if hours <= 6 else 24, "hours_to_close": hours,
               "yes_bid": r["yes_bid"], "yes_ask": r["yes_ask"], "mid": (r["yes_bid"] + r["yes_ask"]) / 2,
               "outcome": (1 if r["result"] == "yes" else 0) if r["result"] in ("yes", "no") else None,
               "strike": strike, "period": "forward",
               "last": prob_above(strike, *f_last) if f_last else None,
               "avg12": prob_above(strike, *f_avg) if f_avg else None,
               "nowcast": prob_above(strike, nc, sigma) if nc is not None and sigma else None}
        out.append(finish(row))
    out.sort(key=lambda r: (r["as_of"], r["ticker"]))
    return out


def _target_month(event_ticker: str) -> str:
    import nowcast_model
    y, m = nowcast_model.target_month(event_ticker)
    return f"{y:04d}-{m:02d}"


def _nowcast_sigma() -> float | None:
    try:
        from pipeline import nowcast_sigma
        return nowcast_sigma()
    except Exception:  # noqa: BLE001 - missing files on a fresh machine: no nowcast feature
        return None


def data_fingerprint(rows: list[dict]) -> str:
    """Identifies the exact rows a result came from, so a result is only reused on identical data."""
    import hashlib
    h = hashlib.sha256()
    for r in rows:
        h.update(f"{r['ticker']}|{r['as_of']}|{r['mid']:.4f}|{r['outcome']}\n".encode())
    return h.hexdigest()[:16]


def months(rows: list[dict]) -> list[str]:
    return sorted({r["month"] for r in rows})


def describe(rows: list[dict]) -> dict:
    if not rows:
        return {"rows": 0, "events": 0, "months": []}
    ms = months(rows)
    return {"rows": len(rows), "events": len({r["event_ticker"] for r in rows}), "first_month": ms[0],
            "last_month": ms[-1], "yes_rate": statistics.mean(r["outcome"] for r in rows if r["outcome"] is not None)}



