"""Step 3c: does Kalshi beat a simple rule that only knows past CPI prints?

Two naive forecasters, both using ONLY CPI values released before the snapshot time:
  - "last":  next month's CPI change will be about the same as last month's.
  - "avg12": next month's CPI change will be about the average of the last 12 months.
Each turns its guess into a probability for every Kalshi bracket with a normal curve.

The released value for each month comes from Kalshi's own `expiration_value`, which is
the first-release number the market settled on (no later revisions can leak in).
"""

import csv
import json
import math
import random
import re
import statistics
from datetime import datetime
from pathlib import Path

from fetch_candles import latest_markets_file, parse_time

SNAPSHOTS = Path("data/processed/cpi_snapshots.csv")
MIN_HISTORY = 12  # months of past prints needed before a baseline is allowed to forecast
# BLS published no October 2025 CPI (2025 shutdown), yet Kalshi's archive shows a value.
# Keep it out of the baselines' history so a questionable number can't help them.
SUSPECT_EVENTS = {"KXCPI-25OCT"}

STRIKE_RE = re.compile(r"-T(N?)(-?\d+(?:\.\d+)?)$")


def strike_from_ticker(ticker: str) -> float:
    """'KXCPI-26AUG-T0.3' -> 0.3, 'KXCPI-26AUG-T-0.1' -> -0.1, 'CPI-22AUG-TN0.4' -> -0.4."""
    m = STRIKE_RE.search(ticker)
    if not m:
        raise ValueError(f"can't read strike from {ticker}")
    value = float(m.group(2))
    return -value if m.group(1) == "N" else value


def parse_release(s: str) -> float:
    """Kalshi stores the released value as text like '0.3', '0.30', '0.3%' or '.9%'."""
    return float(s.strip().rstrip("%"))


def load_releases(markets: list[dict]) -> list[dict]:
    """One row per monthly CPI event: when it was known and what it was, oldest first."""
    events = {}
    for m in markets:
        if m.get("expiration_value") in (None, ""):
            continue
        events.setdefault(m["event_ticker"], {
            "event": m["event_ticker"],
            "known_at": parse_time(m["close_time"]),
            "value": parse_release(m["expiration_value"]),
        })
    return sorted(events.values(), key=lambda e: e["known_at"])


def normal_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def prob_above(strike: float, mu: float, sigma: float) -> float:
    """P(released value, rounded to 0.1, is MORE than strike).

    A print of strike + 0.1 or higher counts, so anything above strike + 0.05 before rounding.
    Clipped to [0.01, 0.99] so one overconfident guess can't dominate the score.
    """
    p = 1 - normal_cdf((strike + 0.05 - mu) / sigma)
    return min(max(p, 0.01), 0.99)


def history_before(releases: list[dict], as_of: datetime) -> list[float]:
    """Values of every release that was public strictly before as_of (the leak guard)."""
    return [r["value"] for r in releases if r["known_at"] < as_of and r["event"] not in SUSPECT_EVENTS]


def forecast(history: list[float], kind: str) -> tuple[float, float] | None:
    if len(history) < MIN_HISTORY:
        return None
    recent = history[-MIN_HISTORY:]
    if kind == "last":
        diffs = [b - a for a, b in zip(recent, recent[1:])]
        return recent[-1], max(statistics.stdev(diffs), 0.1)
    if kind == "avg12":
        return statistics.mean(recent), max(statistics.stdev(recent), 0.1)
    raise ValueError(kind)


def cluster_bootstrap_diff(rows: list[dict], a: str, b: str, n_boot: int = 2000, seed: int = 0):
    """95% interval for mean (a_sqerr - b_sqerr), resampling whole MONTHS, not single rows.

    The 8 or so brackets in one month all depend on the same CPI print, so they are not
    independent. Resampling months keeps that honest; resampling rows would overstate certainty.
    """
    by_event = {}
    for r in rows:
        by_event.setdefault(r["event_ticker"], []).append((r[a] - r["outcome"]) ** 2 - (r[b] - r["outcome"]) ** 2)
    events = list(by_event)
    rng = random.Random(seed)
    stats = []
    for _ in range(n_boot):
        sample = [d for e in rng.choices(events, k=len(events)) for d in by_event[e]]
        stats.append(sum(sample) / len(sample))
    stats.sort()
    return stats[int(0.025 * n_boot)], stats[int(0.975 * n_boot)]


def build_rows() -> list[dict]:
    markets = json.loads(latest_markets_file().read_text(encoding="utf-8"))["markets"]
    releases = load_releases(markets)
    out = []
    with SNAPSHOTS.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            as_of = datetime.fromisoformat(r["as_of"])
            hist = history_before(releases, as_of)
            f_last, f_avg = forecast(hist, "last"), forecast(hist, "avg12")
            if f_last is None:
                continue
            strike = strike_from_ticker(r["ticker"])
            out.append({
                "ticker": r["ticker"],
                "event_ticker": r["event_ticker"],
                "horizon_h": int(r["horizon_h"]),
                "yes_bid": float(r["yes_bid"]),
                "yes_ask": float(r["yes_ask"]),
                "kalshi": float(r["mid"]),
                "last": prob_above(strike, *f_last),
                "avg12": prob_above(strike, *f_avg),
                "outcome": int(r["outcome"]),
            })
    return out


def brier(rows: list[dict], key: str) -> float:
    return sum((r[key] - r["outcome"]) ** 2 for r in rows) / len(rows)


def main() -> None:
    rows = build_rows()
    for h in (24, 1):
        sub = [r for r in rows if r["horizon_h"] == h]
        months = len({r["event_ticker"] for r in sub})
        print(f"\nT-{h}h: {len(sub)} markets across {months} months (same rows for every forecaster)")
        for key in ("kalshi", "last", "avg12"):
            print(f"  {key:>7}  Brier = {brier(sub, key):.4f}")
        print(f"  coin flip Brier = 0.2500")
        for key in ("last", "avg12"):
            lo, hi = cluster_bootstrap_diff(sub, key, "kalshi")
            print(f"  {key} minus kalshi: 95% CI [{lo:+.4f}, {hi:+.4f}]  (above 0 = Kalshi better)")


if __name__ == "__main__":
    main()
