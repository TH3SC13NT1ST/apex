"""Step 3d: would any simple rule have made money trading these markets, after fees?

This is a paper calculation on past data. It places no orders and uses no account.

Rules tested (all decided before looking at their results):
  - "baseline-avg12": buy whichever side the avg12 forecaster thinks is cheap by more
    than 5 cents after fees.
  - "fade-longshots": buy NO on every contract whose YES mid is between 5% and 20%.
    The favorite-longshot bias (longshots are overpriced) is a documented pattern in
    betting and prediction markets, so it's a fair hypothesis to test.

Costs: you buy YES at the ask, NO at (1 - YES bid), plus Kalshi's taker fee,
round_up(0.07 * P * (1 - P)) per contract, in cents. Fills assume the quoted price was
available for one contract, which is optimistic: the candle has no order-book depth.
"""

import math
import random

from baseline import build_rows

MARGIN = 0.05


def taker_fee(price: float) -> float:
    """Kalshi's standard taker fee for one contract at `price` dollars, rounded up to the cent."""
    return math.ceil(round(0.07 * price * (1 - price) * 100, 6)) / 100


def trade(row: dict, side: str) -> dict:
    """Profit per contract of buying `side` at the quoted price, after the fee."""
    price = row["yes_ask"] if side == "yes" else 1 - row["yes_bid"]
    payout = row["outcome"] if side == "yes" else 1 - row["outcome"]
    return {"event_ticker": row["event_ticker"], "cost": price, "pnl": payout - price - taker_fee(price)}


def rule_baseline(row: dict) -> str | None:
    p = row["avg12"]
    yes_cost = row["yes_ask"]
    no_cost = 1 - row["yes_bid"]
    if 0 < yes_cost < 1 and p - yes_cost - taker_fee(yes_cost) > MARGIN:
        return "yes"
    if 0 < no_cost < 1 and (1 - p) - no_cost - taker_fee(no_cost) > MARGIN:
        return "no"
    return None


def rule_fade_longshots(row: dict) -> str | None:
    return "no" if 0.05 <= row["kalshi"] <= 0.20 else None


def summarize(trades: list[dict], n_boot: int = 2000, seed: int = 0) -> dict:
    if not trades:
        return {"n": 0}
    by_event = {}
    for t in trades:
        by_event.setdefault(t["event_ticker"], []).append(t["pnl"])
    events = list(by_event)
    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        s = [p for e in rng.choices(events, k=len(events)) for p in by_event[e]]
        boots.append(sum(s) / len(s))
    boots.sort()
    pnl = [t["pnl"] for t in trades]
    return {
        "n": len(trades),
        "months": len(events),
        "win_rate": sum(p > 0 for p in pnl) / len(pnl),
        "avg_pnl": sum(pnl) / len(pnl),
        "total": sum(pnl),
        "ci": (boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot)]),
    }


def main() -> None:
    rows = build_rows()
    for h in (24, 1):
        sub = [r for r in rows if r["horizon_h"] == h]
        print(f"\nT-{h}h ({len(sub)} markets)")
        for name, rule in (("baseline-avg12", rule_baseline), ("fade-longshots", rule_fade_longshots)):
            trades = [trade(r, side) for r in sub if (side := rule(r))]
            s = summarize(trades)
            if s["n"] == 0:
                print(f"  {name:>15}: no trades")
                continue
            lo, hi = s["ci"]
            print(f"  {name:>15}: {s['n']} trades in {s['months']} months, win rate {s['win_rate']:.0%}, "
                  f"avg {s['avg_pnl'] * 100:+.1f} cents/contract (95% CI {lo * 100:+.1f} to {hi * 100:+.1f}), "
                  f"total {s['total']:+.2f} $ per 1-contract bets")


if __name__ == "__main__":
    main()
