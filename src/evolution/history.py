"""Historical price snapshots for the Evolution Engine's additional forecasting problems.

For each problem series (core CPI, payrolls, unemployment, fed funds) this downloads the hourly
candlesticks of every settled DEVELOPMENT market (closing before the holdout date) from Kalshi's free
public archive, and builds T-24h / T-1h snapshots exactly like the CPI work (src/snapshots.py): only
candles that had FINISHED by the snapshot time are used.

Holdout: each new problem gets its own locked holdout from the start, the same date as CPI (events
closing on or after 2025-09-01), fixed on 2026-12-19 before any of these series' prices were looked at.
Holdout markets' prices are not even downloaded; that happens only if and when a holdout is opened.

    python src/evolve.py fetch-history [--max N]     # resumable; files already on disk are skipped
"""

import csv
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from evolution import guard

BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
SETTLED_DIR = Path("data/raw/kalshi/settled")
CANDLES_DIR = Path("data/raw/kalshi/candles")
PROCESSED = Path("data/processed")
LOOKBACK = timedelta(hours=48)
HORIZONS = (24, 1)


def settled_markets(series: str, settled_dir: Path = SETTLED_DIR) -> list[dict]:
    """Every archived market of a series, newest file wins per ticker."""
    out = {}
    for f in sorted(settled_dir.glob(f"{series}_historical_*.json")):
        for m in json.loads(f.read_text(encoding="utf-8"))["markets"]:
            out[m["ticker"]] = m
    return list(out.values())


def dev_markets(series: str, settled_dir: Path = SETTLED_DIR) -> list[dict]:
    return [m for m in settled_markets(series, settled_dir)
            if m.get("result") in ("yes", "no") and m.get("close_time") and not guard.is_holdout(m["close_time"])]


def _parse(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def fetch(series_list: list[str], max_requests: int = 5000, get=None, sleep=time.sleep) -> dict:
    """Download missing candle files for development markets. Never overwrites a file."""
    if get is None:
        import requests
        get = requests.get
    CANDLES_DIR.mkdir(parents=True, exist_ok=True)
    done = {"fetched": 0, "skipped": 0, "errors": 0}
    for series in series_list:
        for m in dev_markets(series, SETTLED_DIR):
            path = CANDLES_DIR / f"{m['ticker']}.json"
            if path.exists():
                done["skipped"] += 1
                continue
            if done["fetched"] + done["errors"] >= max_requests:
                return {**done, "stopped": "request limit"}
            close = _parse(m["close_time"])
            try:
                r = get(f"{BASE_URL}/historical/markets/{m['ticker']}/candlesticks",
                        params={"start_ts": int((close - LOOKBACK).timestamp()), "end_ts": int(close.timestamp()),
                                "period_interval": 60}, timeout=30)
                r.raise_for_status()
                body = r.json()
            except Exception:  # noqa: BLE001 - count and move on; the next run retries
                done["errors"] += 1
                sleep(1.0)
                continue
            path.write_text(json.dumps({"ticker": m["ticker"], "fetched_at": datetime.now(timezone.utc).isoformat(),
                                        "window_start": (close - LOOKBACK).isoformat(), "window_end": close.isoformat(),
                                        "candlesticks": body.get("candlesticks", [])}), encoding="utf-8")
            done["fetched"] += 1
            sleep(0.2)
    return done


def price_at(candles: list[dict], as_of_ts: int) -> dict | None:
    """Same rule as src/snapshots.py: the last candle that ENDED by as_of_ts, valid book only."""
    known = [c for c in candles if c["end_period_ts"] <= as_of_ts]
    if not known:
        return None
    c = max(known, key=lambda c: c["end_period_ts"])
    try:
        bid = float(c["yes_bid"]["close"])
        ask = float(c["yes_ask"]["close"])
    except (KeyError, TypeError, ValueError):
        return None
    if bid > 1 or ask > 1:  # some archives quote in cents
        bid, ask = bid / 100, ask / 100
    if ask <= 0 or ask < bid:
        return None
    return {"yes_bid": bid, "yes_ask": ask, "mid": (bid + ask) / 2, "candle_end_ts": c["end_period_ts"]}


def snapshot_rows(series: str, candles_dir: Path = CANDLES_DIR, settled_dir: Path = SETTLED_DIR) -> list[dict]:
    rows = []
    for m in dev_markets(series, settled_dir):
        path = candles_dir / f"{m['ticker']}.json"
        if not path.exists():
            continue
        candles = json.loads(path.read_text(encoding="utf-8"))["candlesticks"]
        close = _parse(m["close_time"])
        for h in HORIZONS:
            as_of = close - timedelta(hours=h)
            snap = price_at(candles, int(as_of.timestamp()))
            if snap is None:
                continue
            rows.append({"ticker": m["ticker"], "event_ticker": m["event_ticker"], "close_time": close.isoformat(),
                         "horizon_h": h, "as_of": as_of.isoformat(), **snap,
                         "outcome": 1 if m["result"] == "yes" else 0})
    guard.assert_no_holdout(rows)
    return rows


def write_snapshots(series: str) -> Path | None:
    rows = snapshot_rows(series)
    if not rows:
        return None
    PROCESSED.mkdir(parents=True, exist_ok=True)
    path = PROCESSED / f"{series.lower()}_dev_snapshots.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return path
