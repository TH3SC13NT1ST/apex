"""Step 5b: does the Cleveland Fed nowcast know something Kalshi's price doesn't?

For each Kalshi CPI snapshot, take the nowcast of headline CPI (month over month) as it
stood on the last day STRICTLY BEFORE the snapshot date, turn it into a probability for
the bracket with a normal curve, and compare with Kalshi's price.

The curve's width (sigma) comes from the nowcast's own past misses: nowcast-the-day-before
vs the first-release print, using only months already released before the snapshot.

Holdout: months that closed on or after HOLDOUT_START are locked. `main()` scores only
the development months unless you pass --holdout, which should be run once, after the
test is written down in the research log.
"""

import csv
import json
import statistics
import sys
from datetime import date, datetime
from pathlib import Path

from baseline import load_releases, prob_above, strike_from_ticker, cluster_bootstrap_diff, brier
from fetch_candles import latest_markets_file
from trade_check import summarize, taker_fee, trade

NOWCAST_DIR = Path("data/raw/clevelandfed")
SNAPSHOTS = Path("data/processed/cpi_snapshots.csv")
HOLDOUT_START = datetime.fromisoformat("2025-09-01T00:00:00+00:00")
MIN_ERRORS = 12
MARGIN = 0.05

MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


def target_month(event_ticker: str) -> tuple[int, int]:
    """'KXCPI-26AUG' or 'CPI-22AUG' -> (2026, 8)."""
    code = event_ticker.split("-")[1]
    return 2000 + int(code[:2]), MONTHS[code[2:]]


def load_nowcasts() -> dict[tuple[int, int], list[tuple[date, float]]]:
    """{(year, month): [(day the nowcast was published, CPI m/m nowcast), ...]} sorted by day."""
    files = sorted(NOWCAST_DIR.glob("nowcast_month_2*.json"))
    if not files:
        raise FileNotFoundError("Run src/fetch_nowcast.py first.")
    charts = json.loads(files[-1].read_text(encoding="utf-8-sig"))
    out = {}
    for c in charts:
        y, m = (int(x) for x in c["chart"]["subcaption"].split("-"))
        labels = [x["label"] for x in c["categories"][0]["category"]]
        series = next((s for s in c["dataset"] if s["seriesname"] == "CPI Inflation"), None)
        if series is None:
            continue
        points = []
        for label, v in zip(labels, series["data"]):
            if v.get("value") in ("", None) or "/" not in label:
                continue
            mm, dd = (int(x) for x in label.split("/"))
            year = y + 1 if mm < m else y  # labels run from the target month into the next, maybe across New Year
            points.append((date(year, mm, dd), float(v["value"])))
        if points:
            out[(y, m)] = sorted(points)
    return out


def nowcast_before(points: list[tuple[date, float]], as_of: datetime) -> float | None:
    """Latest nowcast dated strictly before the snapshot's calendar day (a same-day value might be newer)."""
    known = [v for d, v in points if d < as_of.date()]
    return known[-1] if known else None


def build_rows() -> list[dict]:
    markets = json.loads(latest_markets_file().read_text(encoding="utf-8"))["markets"]
    releases = load_releases(markets)
    nowcasts = load_nowcasts()
    # The nowcast's miss for each released month, using the nowcast from the day before release.
    misses = []
    for r in releases:
        pts = nowcasts.get(target_month(r["event"]))
        nc = nowcast_before(pts, r["known_at"]) if pts else None
        if nc is not None and r["event"] != "KXCPI-25OCT":
            misses.append((r["known_at"], r["value"] - nc))
    rows = []
    with SNAPSHOTS.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            as_of = datetime.fromisoformat(r["as_of"])
            pts = nowcasts.get(target_month(r["event_ticker"]))
            nc = nowcast_before(pts, as_of) if pts else None
            past = [e for t, e in misses if t < as_of]
            if nc is None or len(past) < MIN_ERRORS:
                continue
            sigma = max(statistics.pstdev(past[-24:]), 0.05)
            rows.append({
                "ticker": r["ticker"],
                "event_ticker": r["event_ticker"],
                "close_time": datetime.fromisoformat(r["close_time"]),
                "horizon_h": int(r["horizon_h"]),
                "yes_bid": float(r["yes_bid"]),
                "yes_ask": float(r["yes_ask"]),
                "kalshi": float(r["mid"]),
                "nowcast": prob_above(strike_from_ticker(r["ticker"]), nc, sigma),
                "outcome": int(r["outcome"]),
            })
    return rows


def rule_nowcast(row: dict) -> str | None:
    p, yes_cost, no_cost = row["nowcast"], row["yes_ask"], 1 - row["yes_bid"]
    if 0 < yes_cost < 1 and p - yes_cost - taker_fee(yes_cost) > MARGIN:
        return "yes"
    if 0 < no_cost < 1 and (1 - p) - no_cost - taker_fee(no_cost) > MARGIN:
        return "no"
    return None


def report(rows: list[dict], label: str) -> None:
    print(f"\n=== {label} ===")
    for h in (24, 1):
        sub = [r for r in rows if r["horizon_h"] == h]
        if not sub:
            continue
        months = len({r["event_ticker"] for r in sub})
        print(f"T-{h}h: {len(sub)} markets, {months} months")
        print(f"  Brier  kalshi {brier(sub, 'kalshi'):.4f}   nowcast {brier(sub, 'nowcast'):.4f}")
        lo, hi = cluster_bootstrap_diff(sub, "nowcast", "kalshi")
        print(f"  nowcast minus kalshi: 95% CI [{lo:+.4f}, {hi:+.4f}]  (below 0 = nowcast better)")
        trades = [trade(r, s) for r in sub if (s := rule_nowcast(r))]
        s = summarize(trades)
        if s["n"]:
            lo, hi = s["ci"]
            print(f"  trade when nowcast disagrees by >5c after fees: {s['n']} trades, win rate {s['win_rate']:.0%}, "
                  f"avg {s['avg_pnl'] * 100:+.1f} c/contract (95% CI {lo * 100:+.1f} to {hi * 100:+.1f})")
        else:
            print("  no trades")


def main() -> None:
    rows = build_rows()
    dev = [r for r in rows if r["close_time"] < HOLDOUT_START]
    report(dev, f"development months (closed before {HOLDOUT_START:%Y-%m-%d})")
    if "--holdout" in sys.argv:
        hold = [r for r in rows if r["close_time"] >= HOLDOUT_START]
        report(hold, "LOCKED HOLDOUT (run once)")


if __name__ == "__main__":
    main()
