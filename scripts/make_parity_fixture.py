"""Write web/src/lib/__fixtures__/parity.json: synthetic inputs plus the Python research code's outputs.

The browser backtester (web/src/lib/backtest.ts) is a port of src/backtest.py and src/trade_check.py.
Its tests load this file and check the TypeScript gives the same numbers, so the two can't drift.
The inputs are synthetic (seeded random walks), so no market data is committed to the repo.

Run from the repo root:  .venv\\Scripts\\python scripts\\make_parity_fixture.py
"""

import json
import random
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "src")
import backtest  # noqa: E402
import trade_check  # noqa: E402
from fetch_etfs import CASH, UNIVERSE  # noqa: E402

OUT = Path("web/src/lib/__fixtures__/parity.json")


def etf_case():
    rng = np.random.default_rng(42)
    idx = pd.date_range("2010-01-31", periods=120, freq="ME")
    cols = sorted(list(UNIVERSE) + [CASH])
    drift = {c: rng.uniform(-0.004, 0.01) for c in cols}
    drift[CASH] = 0.001
    vol = {c: (0.002 if c == CASH else rng.uniform(0.02, 0.06)) for c in cols}
    prices = pd.DataFrame({c: 100 * np.cumprod(1 + rng.normal(drift[c], vol[c], len(idx))) for c in cols}, index=idx)
    tw = backtest.trend_weights(prices)
    p = prices.loc[tw.index[0]:]
    risky = list(UNIVERSE)
    strategies = {
        "trend": backtest.run(p, tw),
        "equal-weight hold": backtest.run(p, backtest.fixed_weights(p, {k: 1 / len(risky) for k in risky})),
        "60/40 SPY/IEF": backtest.run(p, backtest.fixed_weights(p, {"SPY": 0.6, "IEF": 0.4})),
        "SPY only": backtest.run(p, backtest.fixed_weights(p, {"SPY": 1.0})),
    }
    rf = p[CASH].pct_change()
    ix = strategies["trend"].index
    expected = {name: {k: float(v) for k, v in backtest.stats(r.loc[ix], rf).items()} for name, r in strategies.items()}
    ci = backtest.bootstrap_sharpe_diff(strategies["trend"].loc[ix], strategies["SPY only"].loc[ix], rf.loc[ix])
    return {
        "input": {"dates": [d.strftime("%Y-%m-%d") for d in idx], "cash": CASH, "universe": risky,
                  "labels": UNIVERSE, "prices": {c: prices[c].tolist() for c in cols}},
        "first_month": ix[0].strftime("%Y-%m"), "months": len(ix), "cost_bp": backtest.COST * 1e4,
        "expected": expected, "trend_returns": strategies["trend"].loc[ix].tolist(),
        "sharpe_diff_ci_vs_spy": [float(ci[0]), float(ci[1])],
    }


def kalshi_case():
    rnd = random.Random(7)
    rows = []
    for e in range(40):
        event = f"KXCPI-{e:02d}"
        for k in range(8):
            mid = round(rnd.uniform(0.01, 0.99), 2)
            bid, ask = max(round(mid - 0.01, 2), 0.0), min(round(mid + 0.01, 2), 1.0)
            y = int(rnd.random() < mid * 0.9)
            for h in (24, 1):
                rows.append({"ticker": f"{event}-T{k}", "event": event, "close": f"2024-{(e % 12) + 1:02d}-10", "h": h,
                             "bid": bid, "ask": ask, "mid": (bid + ask) / 2, "last": 0.5,
                             "avg12": round(min(max(mid + rnd.uniform(-0.2, 0.2), 0.01), 0.99), 4),
                             "nowcast": None, "y": y})
    out = {}
    for name, rule in (("fade", trade_check.rule_fade_longshots), ("avg12", trade_check.rule_baseline)):
        for h in (24, 1):
            sub = [{**r, "event_ticker": r["event"], "yes_bid": r["bid"], "yes_ask": r["ask"], "kalshi": r["mid"],
                    "outcome": r["y"]} for r in rows if r["h"] == h]
            trades = [trade_check.trade(r, s) for r in sub if (s := rule(r))]
            s = trade_check.summarize(trades)
            out[f"{name}_{h}"] = {k: s[k] for k in ("n", "months", "win_rate", "avg_pnl", "total")} if s["n"] else {"n": 0}
    fees = {f"{p:.2f}": trade_check.taker_fee(p) for p in (0.01, 0.05, 0.10, 0.33, 0.50, 0.77, 0.99)}
    return {"rows": rows, "expected": out, "fees": fees}


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"etf": etf_case(), "kalshi": kalshi_case()}), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
