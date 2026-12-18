"""Step 6: the independent risk check every proposed trade must pass (skeleton, no broker).

Strategy code proposes; this module disposes. It never places orders and it has no way
to be loosened by a strategy: limits live in RiskLimits, and changing them is a code
change you make by hand, logged in docs/decisions.md.

Limits are the proposed first-live-phase numbers from the Phase 0 report, Section 19:
  - at most 2% of the account at risk on one position
  - at most 10% at risk in one event (e.g. all brackets of one CPI month)
  - stop for the day after a 3% loss, for the week after 6%
  - no adding to a position that is losing (no averaging down)
  - no trading on prices older than a few minutes
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass(frozen=True)
class RiskLimits:
    max_position_risk: float = 0.02
    max_event_risk: float = 0.10
    daily_loss_stop: float = 0.03
    weekly_loss_stop: float = 0.06
    max_quote_age: timedelta = timedelta(minutes=5)


@dataclass
class Proposal:
    """A structured trade proposal (a cut-down version of the report's decision record)."""
    ticker: str
    event: str
    side: str  # "yes" or "no"
    contracts: int
    price: float  # dollars per contract you'd pay, fee included
    quote_time: datetime
    hypothesis: str
    est_prob: float  # model's probability that the side you buy wins

    @property
    def max_loss(self) -> float:
        return self.contracts * self.price  # a binary contract can lose at most what you paid

    @property
    def expected_value(self) -> float:
        return self.contracts * (self.est_prob - self.price)


@dataclass
class Book:
    equity: float
    open_risk_by_event: dict = field(default_factory=dict)
    open_positions: dict = field(default_factory=dict)  # ticker -> {"side", "avg_price", "mark"}
    pnl_today: float = 0.0
    pnl_this_week: float = 0.0
    halted: bool = False


def check(p: Proposal, book: Book, now: datetime, limits: RiskLimits = RiskLimits()) -> list[str]:
    """Return the reasons to REJECT. An empty list means approved."""
    why = []
    if book.halted:
        why.append("trading is halted (kill switch)")
    if p.side not in ("yes", "no") or p.contracts <= 0 or not 0 < p.price < 1:
        why.append("malformed order")
    if not p.hypothesis.strip():
        why.append("no written hypothesis")
    if p.expected_value <= 0:
        why.append("expected value after fees is not positive")
    if now - p.quote_time > limits.max_quote_age:
        why.append("stale quote")
    if p.max_loss > limits.max_position_risk * book.equity:
        why.append(f"position risk {p.max_loss:.2f} > {limits.max_position_risk:.0%} of equity")
    event_risk = book.open_risk_by_event.get(p.event, 0.0) + p.max_loss
    if event_risk > limits.max_event_risk * book.equity:
        why.append(f"event risk {event_risk:.2f} > {limits.max_event_risk:.0%} of equity")
    if -book.pnl_today >= limits.daily_loss_stop * book.equity:
        why.append("daily loss stop hit")
    if -book.pnl_this_week >= limits.weekly_loss_stop * book.equity:
        why.append("weekly loss stop hit")
    pos = book.open_positions.get(p.ticker)
    if pos and pos["side"] == p.side and pos["mark"] < pos["avg_price"]:
        why.append("averaging down into a losing position")
    return why
