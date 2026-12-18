"""Step 4a: download daily ETF prices (adjusted for splits and dividends) for the backtester.

Source: Yahoo Finance through the free `yfinance` package. It is unofficial and meant for
personal research, so treat it as good-enough data, not a licensed feed. Raw files are
saved with a timestamp and never edited, like the Kalshi data.
"""

from datetime import datetime, timezone
from pathlib import Path

import yfinance as yf

# One ETF per broad asset class, all trading since at least early 2006.
UNIVERSE = {
    "SPY": "US stocks",
    "EFA": "developed ex-US stocks",
    "EEM": "emerging-market stocks",
    "VNQ": "US real estate",
    "IEF": "7-10y Treasuries",
    "TLT": "20y+ Treasuries",
    "GLD": "gold",
    "DBC": "commodities",
}
CASH = "SHY"  # 1-3y Treasuries, stands in for cash
OUT_DIR = Path("data/raw/etf")


def main() -> None:
    tickers = list(UNIVERSE) + [CASH]
    prices = yf.download(tickers, start="2000-01-01", auto_adjust=True, progress=False)["Close"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = OUT_DIR / f"etf_prices_{stamp}.csv"
    prices.to_csv(path)
    first = prices.apply(lambda s: s.first_valid_index().date())
    print(f"saved {len(prices)} days x {len(tickers)} ETFs -> {path}")
    print("first day with data:", dict(first))


if __name__ == "__main__":
    main()
