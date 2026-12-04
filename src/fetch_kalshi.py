"""Step 1: download settled Kalshi CPI markets (read-only, no login needed)."""

import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
SERIES_TICKER = "KXCPI"  # monthly CPI change markets
RAW_DIR = Path("data/raw/kalshi")


def fetch_historical_markets(series_ticker: str) -> list[dict]:
    """Return every archived (settled) market in a series, following the cursor."""
    markets: list[dict] = []
    cursor = None
    while True:
        params = {"series_ticker": series_ticker, "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        resp = requests.get(f"{BASE_URL}/historical/markets", params=params, timeout=30)
        resp.raise_for_status()  # turn 4xx/5xx into an exception instead of bad data
        body = resp.json()
        page = body.get("markets", [])
        markets.extend(page)
        cursor = body.get("cursor")
        if not cursor or not page:  # no more pages
            return markets
        time.sleep(0.2)  # be polite to a free public API


def save_raw(markets: list[dict], series_ticker: str) -> Path:
    """Write the untouched API response to a new, timestamped file. Never overwrite."""
    fetched_at = datetime.now(timezone.utc)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"{series_ticker}_historical_{fetched_at:%Y%m%dT%H%M%SZ}.json"
    payload = {
        "source": f"{BASE_URL}/historical/markets",
        "series_ticker": series_ticker,
        "fetched_at": fetched_at.isoformat(),
        "count": len(markets),
        "markets": markets,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def summarize(markets: list[dict]) -> None:
    events = {m["event_ticker"] for m in markets}
    results = Counter(m.get("result") for m in markets)
    print(f"{len(markets)} markets across {len(events)} monthly events")
    print(f"results: {dict(results)}")
    for m in sorted(markets, key=lambda m: m["close_time"])[-3:]:
        print(f"  {m['ticker']:<22} result={m['result']:<4} last_price={m.get('last_price_dollars')}  {m['title']}")


if __name__ == "__main__":
    markets = fetch_historical_markets(SERIES_TICKER)
    path = save_raw(markets, SERIES_TICKER)
    summarize(markets)
    print(f"saved -> {path}")
