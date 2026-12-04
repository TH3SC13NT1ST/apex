"""Step 2b: price at T-24h and T-1h before each CPI market closed, joined to its outcome."""

import csv
import json
from datetime import timedelta
from pathlib import Path

from fetch_candles import CANDLES_DIR, latest_markets_file, parse_time

OUT_PATH = Path("data/processed/cpi_snapshots.csv")
HORIZONS_HOURS = [24, 1]


def price_at(candles: list[dict], as_of_ts: int) -> dict | None:
    """Midpoint of bid and ask from the last candle that ENDED at or before as_of_ts.

    Only candles that were finished by as_of_ts are allowed. A candle ending later
    contains information from the future, which is exactly the leak we must avoid.
    """
    known = [c for c in candles if c["end_period_ts"] <= as_of_ts]
    if not known:
        return None
    c = max(known, key=lambda c: c["end_period_ts"])
    bid = float(c["yes_bid"]["close"])
    ask = float(c["yes_ask"]["close"])
    if ask <= 0 or ask < bid:  # empty or broken order book
        return None
    return {"candle_end_ts": c["end_period_ts"], "yes_bid": bid, "yes_ask": ask, "mid": (bid + ask) / 2}


def brier(rows: list[dict]) -> float:
    """Mean of (forecast - outcome)^2. 0 is perfect; always saying 50% scores 0.25."""
    return sum((r["mid"] - r["outcome"]) ** 2 for r in rows) / len(rows)


def build_rows() -> list[dict]:
    markets = json.loads(latest_markets_file().read_text(encoding="utf-8"))["markets"]
    rows = []
    for m in markets:
        if m["result"] not in ("yes", "no"):
            continue
        path = CANDLES_DIR / f"{m['ticker']}.json"
        if not path.exists():
            continue
        candles = json.loads(path.read_text(encoding="utf-8"))["candlesticks"]
        close = parse_time(m["close_time"])
        for h in HORIZONS_HOURS:
            as_of = close - timedelta(hours=h)
            snap = price_at(candles, int(as_of.timestamp()))
            if snap is None:
                continue
            rows.append({
                "ticker": m["ticker"],
                "event_ticker": m["event_ticker"],
                "close_time": close.isoformat(),
                "horizon_h": h,
                "as_of": as_of.isoformat(),
                **snap,
                "outcome": 1 if m["result"] == "yes" else 0,
            })
    return rows


def main() -> None:
    rows = build_rows()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} rows -> {OUT_PATH}")
    for h in HORIZONS_HOURS:
        subset = [r for r in rows if r["horizon_h"] == h]
        print(f"T-{h:>2}h: {len(subset)} markets, Brier = {brier(subset):.4f}")


if __name__ == "__main__":
    main()
