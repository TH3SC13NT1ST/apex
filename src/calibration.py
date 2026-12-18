"""Step 3a: is Kalshi calibrated? Do things priced at 70% happen about 70% of the time?"""

import csv
from pathlib import Path

SNAPSHOTS = Path("data/processed/cpi_snapshots.csv")


def load_rows(path: Path = SNAPSHOTS) -> list[dict]:
    """Read the Step 2 CSV. csv gives back text, so convert the numbers we need."""
    with path.open(encoding="utf-8") as f:
        return [
            {"horizon_h": int(r["horizon_h"]), "mid": float(r["mid"]), "outcome": int(r["outcome"])}
            for r in csv.DictReader(f)
        ]


def calibration_table(rows: list[dict], n_bins: int = 10) -> list[dict]:
    """Group forecasts into equal-width buckets (0-10%, 10-20%, ...) and compare
    the average forecast in each bucket with how often the event actually happened."""
    buckets = [[] for _ in range(n_bins)]
    for r in rows:
        i = min(int(r["mid"] * n_bins), n_bins - 1)  # a forecast of exactly 1.0 goes in the top bucket
        buckets[i].append(r)
    table = []
    for i, b in enumerate(buckets):
        if not b:
            continue
        table.append({
            "bin": f"{i * 100 // n_bins}-{(i + 1) * 100 // n_bins}%",
            "n": len(b),
            "avg_forecast": sum(r["mid"] for r in b) / len(b),
            "observed": sum(r["outcome"] for r in b) / len(b),
        })
    return table


def print_table(table: list[dict]) -> None:
    print(f"{'bucket':>8} {'n':>4} {'forecast':>9} {'happened':>9}")
    for t in table:
        print(f"{t['bin']:>8} {t['n']:>4} {t['avg_forecast']:>9.2f} {t['observed']:>9.2f}")


if __name__ == "__main__":
    rows = load_rows()
    for h in (24, 1):
        print(f"\nT-{h}h")
        print_table(calibration_table([r for r in rows if r["horizon_h"] == h]))
