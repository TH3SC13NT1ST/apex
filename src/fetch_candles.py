"""Step 2a: download hourly price history for every settled CPI market (read-only)."""

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
MARKETS_DIR = Path("data/raw/kalshi")
CANDLES_DIR = Path("data/raw/kalshi/candles")
LOOKBACK = timedelta(hours=48)  # enough history to find the T-24h price


def latest_markets_file() -> Path:
    """The newest KXCPI file from Step 1 (filenames sort by timestamp)."""
    files = sorted(MARKETS_DIR.glob("KXCPI_historical_*.json"))
    if not files:
        raise FileNotFoundError("No markets file found. Run src/fetch_kalshi.py first.")
    return files[-1]


def parse_time(s: str) -> datetime:
    """Kalshi times look like '2026-07-14T12:25:00Z'. Turn them into timezone-aware datetimes."""
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def fetch_candles(ticker: str, start: datetime, end: datetime) -> dict:
    params = {
        "start_ts": int(start.timestamp()),
        "end_ts": int(end.timestamp()),
        "period_interval": 60,  # hourly candles
    }
    resp = requests.get(f"{BASE_URL}/historical/markets/{ticker}/candlesticks", params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()


def main() -> None:
    markets = json.loads(latest_markets_file().read_text(encoding="utf-8"))["markets"]
    CANDLES_DIR.mkdir(parents=True, exist_ok=True)
    fetched = skipped = 0
    for m in markets:
        path = CANDLES_DIR / f"{m['ticker']}.json"
        if path.exists():  # already downloaded: raw data never changes, so skip
            skipped += 1
            continue
        close = parse_time(m["close_time"])
        body = fetch_candles(m["ticker"], close - LOOKBACK, close)
        payload = {
            "ticker": m["ticker"],
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "window_start": (close - LOOKBACK).isoformat(),
            "window_end": close.isoformat(),
            "candlesticks": body["candlesticks"],
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        fetched += 1
        if fetched % 50 == 0:
            print(f"  {fetched} downloaded...")
        time.sleep(0.2)
    print(f"done: {fetched} downloaded, {skipped} already on disk -> {CANDLES_DIR}")


if __name__ == "__main__":
    main()
