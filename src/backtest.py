"""Step 4b: a small monthly backtester, used first to replicate 12-month trend following.

Strategy (time-series momentum, after Moskowitz, Ooi & Pedersen 2012 and Faber 2007):
at each month end, look at each ETF's return over the past 12 months. If it beat cash
(SHY) over that time, hold it next month; if not, put that slice in cash. Equal slices.

Benchmarks: equal-weight buy-and-hold of the same ETFs (rebalanced monthly), and 60/40
(SPY/IEF). Costs: 10 basis points (0.10%) of every dollar traded, which is generous
for liquid ETFs but stands in for spread and slippage.

The look-ahead rule: weights decided with prices up to month t earn month t+1's return.
`weights.shift(1)` is the one line that enforces it, and a test fails if it's removed.
"""

import random
from pathlib import Path

import numpy as np
import pandas as pd

from fetch_etfs import CASH, OUT_DIR, UNIVERSE

COST = 0.0010
LOOKBACK = 12


def load_monthly() -> pd.DataFrame:
    files = sorted(Path(OUT_DIR).glob("etf_prices_*.csv"))
    if not files:
        raise FileNotFoundError("Run src/fetch_etfs.py first.")
    daily = pd.read_csv(files[-1], index_col=0, parse_dates=True)
    monthly = daily.resample("ME").last()
    last_day = daily.index[-1]
    if last_day < last_day + pd.offsets.BMonthEnd(0):  # the current month isn't finished yet
        monthly = monthly.iloc[:-1]
    return monthly.dropna()  # keep only months where every ETF existed


def trend_weights(prices: pd.DataFrame) -> pd.DataFrame:
    """Weights known at each month end. Columns: the risky ETFs plus CASH."""
    risky = [c for c in prices.columns if c != CASH]
    past = prices / prices.shift(LOOKBACK) - 1
    on = past[risky].gt(past[CASH], axis=0)  # beat cash over 12 months?
    w = on.astype(float) / len(risky)
    w[CASH] = 1 - w.sum(axis=1)
    return w[past[risky].notna().all(axis=1)]


def fixed_weights(prices: pd.DataFrame, mix: dict) -> pd.DataFrame:
    w = pd.DataFrame(0.0, index=prices.index, columns=prices.columns)
    for k, v in mix.items():
        w[k] = v
    return w


def run(prices: pd.DataFrame, weights: pd.DataFrame, cost: float = COST) -> pd.Series:
    """Monthly net returns. Weights at month t are applied to month t+1's return."""
    rets = prices.pct_change()
    held = weights.shift(1)  # THE look-ahead guard
    gross = (held * rets).sum(axis=1, min_count=1)
    turnover = held.diff().abs().sum(axis=1)
    net = gross - cost * turnover
    return net[held.notna().all(axis=1)]


def stats(r: pd.Series, rf: pd.Series) -> dict:
    years = len(r) / 12
    wealth = (1 + r).cumprod()
    excess = r - rf.reindex(r.index)
    return {
        "CAGR": wealth.iloc[-1] ** (1 / years) - 1,
        "vol": r.std() * np.sqrt(12),
        "Sharpe": excess.mean() / excess.std() * np.sqrt(12),
        "maxDD": (wealth / wealth.cummax() - 1).min(),
        "worst_month": r.min(),
    }


def bootstrap_sharpe_diff(a: pd.Series, b: pd.Series, rf: pd.Series, n: int = 2000, block: int = 12, seed: int = 0):
    """95% interval for Sharpe(a) - Sharpe(b), resampling 12-month blocks to keep streaks together."""
    ea, eb = (a - rf).values, (b - rf).values
    T = len(ea)
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        idx = []
        while len(idx) < T:
            s = rng.randrange(0, T - block)
            idx.extend(range(s, s + block))
        idx = idx[:T]
        xa, xb = ea[idx], eb[idx]
        out.append(xa.mean() / xa.std() * np.sqrt(12) - xb.mean() / xb.std() * np.sqrt(12))
    out.sort()
    return out[int(0.025 * n)], out[int(0.975 * n)]


def main() -> None:
    prices = load_monthly()
    risky = list(UNIVERSE)
    tw = trend_weights(prices)
    start = tw.index[0]
    p = prices.loc[start:]
    strategies = {
        "trend 12m": run(p, tw),
        "equal-weight hold": run(p, fixed_weights(p, {k: 1 / len(risky) for k in risky})),
        "60/40 SPY/IEF": run(p, fixed_weights(p, {"SPY": 0.6, "IEF": 0.4})),
        "SPY only": run(p, fixed_weights(p, {"SPY": 1.0})),
    }
    rf = p[CASH].pct_change()
    idx = strategies["trend 12m"].index
    print(f"{idx[0]:%b %Y} to {idx[-1]:%b %Y} ({len(idx)} months), costs {COST * 1e4:.0f} bp per $ traded")
    print(f"{'':>18} {'CAGR':>7} {'vol':>7} {'Sharpe':>7} {'maxDD':>7} {'worst mo':>9}")
    for name, r in strategies.items():
        s = stats(r.loc[idx], rf)
        print(f"{name:>18} {s['CAGR']:>7.1%} {s['vol']:>7.1%} {s['Sharpe']:>7.2f} {s['maxDD']:>7.1%} {s['worst_month']:>9.1%}")
    for other in ("equal-weight hold", "60/40 SPY/IEF"):
        lo, hi = bootstrap_sharpe_diff(strategies["trend 12m"].loc[idx], strategies[other].loc[idx], rf.loc[idx])
        print(f"Sharpe(trend) - Sharpe({other}): 95% CI [{lo:+.2f}, {hi:+.2f}]")
    avg_cash = tw.loc[idx[0]:, CASH].mean()
    print(f"trend strategy average cash weight: {avg_cash:.0%}")


if __name__ == "__main__":
    main()
