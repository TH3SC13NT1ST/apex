"""The forecasting problems the Evolution Engine works on. Each has its own champion, leaderboard,
mistake analysis, experiments and forward gate, so "which model works best" is answered per problem.

All are "probability that a Kalshi bracket resolves YES". CPI headline has extra point-in-time features
(last print, 12-month average, Cleveland Fed nowcast); the others start with market-only features
(price, spread, horizon) until a point-in-time data source for them is added and validated.
"""

from dataclasses import dataclass
from pathlib import Path

from evolution import dataset, guard, history

MIN_MONTHS = 14  # 12 months to train the first walk-forward fold, plus at least 2 to test


@dataclass(frozen=True)
class Problem:
    id: str
    series: str
    name: str
    features: tuple
    cpi_features: bool = False


PROBLEMS = {p.id: p for p in [
    Problem("kalshi_cpi_brackets", "KXCPI", "CPI, headline m/m", ("mid", "last", "avg12", "nowcast"), True),
    Problem("kalshi_core_cpi_brackets", "KXCPICORE", "CPI, core m/m", ("mid",)),
    Problem("kalshi_payrolls_brackets", "KXPAYROLLS", "Nonfarm payrolls", ("mid",)),
    Problem("kalshi_unemployment_brackets", "KXU3", "Unemployment rate", ("mid",)),
    Problem("kalshi_fed_rate_brackets", "KXFED", "Fed funds target (upper bound)", ("mid",)),
]}


def dev_rows(p: Problem, snapshots: Path = dataset.SNAPSHOTS) -> list[dict]:
    if p.cpi_features:
        return dataset.dev_rows(snapshots)
    rows = []
    for r in history.snapshot_rows(p.series):
        r = dict(r)
        r.update(period="dev", strike=None, last=None, avg12=None, nowcast=None)
        rows.append(dataset.finish(r))
    guard.assert_no_holdout(rows)
    rows.sort(key=lambda r: (r["close_time"], r["ticker"], -r["horizon_h"]))
    return rows


def usable(rows: list[dict]) -> bool:
    return len(dataset.months(rows)) >= MIN_MONTHS


def models_for(p: Problem, zoo: dict) -> list[str]:
    """Models whose required features this problem has."""
    return [mid for mid, m in zoo.items() if all(f in p.features for f in m.needs)]
