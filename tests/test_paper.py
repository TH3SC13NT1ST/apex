from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

import paper
from store import connect

NOW = datetime(2027, 1, 13, 12, 0, tzinfo=timezone.utc)


def add_market(con, ticker, bid, ask, recorded_at=NOW, close=NOW + timedelta(hours=1, minutes=25), series="KXCPI",
               bid_size=500, ask_size=500):
    event = ticker.rsplit("-", 1)[0]
    con.execute("INSERT OR IGNORE INTO markets (ticker, event_ticker, series, strike_type, floor_strike, close_time) "
                "VALUES (?,?,?,?,?,?)", (ticker, event, series, "greater", 0.3, close.strftime("%Y-%m-%dT%H:%M:%SZ")))
    con.execute("INSERT INTO market_snapshots (ticker, recorded_at, yes_bid, yes_ask, yes_bid_size, yes_ask_size) "
                "VALUES (?,?,?,?,?,?)", (ticker, recorded_at.isoformat(), bid, ask, bid_size, ask_size))


def test_order_fee_matches_kalshi_formula():
    assert paper.order_fee(1, 0.50) == 0.02  # 0.07*0.25 = 1.75c -> 2c
    assert paper.order_fee(100, 0.10) == 0.63  # 0.07*100*0.09 = 63c


def test_fade_trades_longshots_only_with_positive_edge():
    con = connect(":memory:")
    add_market(con, "KXCPI-27JAN-T0.3", 0.09, 0.11)  # mid 0.10: longshot
    add_market(con, "KXCPI-27JAN-T0.1", 0.49, 0.51)  # mid 0.50: not a longshot
    model = lambda p: 0.02  # noqa: E731 - history says these almost never happen
    out = paper.run_kalshi(con, NOW + timedelta(minutes=1), model, lambda e: None, 0.1)
    fades = [t for t in out if t["strategy"] == "kalshi_calibrated_fade_v1"]
    assert [t["ticker"] for t in fades] == ["KXCPI-27JAN-T0.3"]
    t = con.execute("SELECT * FROM paper_trades").fetchone()
    assert t["side"] == "no" and t["entry_price"] == pytest.approx(0.91)
    # 2% of $10,000 at about 0.92 per contract incl. fee
    assert 190 <= t["quantity"] * t["entry_price"] + t["entry_fee"] <= 200
    assert "longshot" in t["reasoning"]


def test_no_trade_when_model_agrees_with_price():
    con = connect(":memory:")
    add_market(con, "KXCPI-27JAN-T0.3", 0.09, 0.11)
    out = paper.run_kalshi(con, NOW + timedelta(minutes=1), lambda p: p, lambda e: None, 0.1)
    assert out == []


def test_stale_quotes_never_trade():
    con = connect(":memory:")
    add_market(con, "KXCPI-27JAN-T0.3", 0.09, 0.11)
    out = paper.run_kalshi(con, NOW + timedelta(minutes=30), lambda p: 0.0, lambda e: None, 0.1)
    assert out == []  # risk.check rejects quotes older than 5 minutes: no back-filling with hindsight


def test_markets_far_from_close_are_skipped():
    con = connect(":memory:")
    add_market(con, "KXCPI-27JUN-T0.3", 0.09, 0.11, close=NOW + timedelta(days=150))
    assert paper.run_kalshi(con, NOW + timedelta(minutes=1), lambda p: 0.0, lambda e: None, 0.1) == []


def test_size_capped_by_displayed_depth():
    con = connect(":memory:")
    add_market(con, "KXCPI-27JAN-T0.3", 0.09, 0.11, bid_size=7)
    paper.run_kalshi(con, NOW + timedelta(minutes=1), lambda p: 0.0, lambda e: None, 0.1)
    assert con.execute("SELECT quantity FROM paper_trades").fetchone()[0] == 7


def test_settlement_closes_position_at_one_or_zero():
    con = connect(":memory:")
    add_market(con, "KXCPI-27JAN-T0.3", 0.09, 0.11)
    paper.run_kalshi(con, NOW + timedelta(minutes=1), lambda p: 0.0, lambda e: None, 0.1)
    con.execute("UPDATE markets SET result = 'no'")
    assert paper.settle_kalshi(con) == 1
    t = dict(con.execute("SELECT * FROM paper_trades").fetchone())
    assert t["exit_price"] == 1.0  # we bought NO and it settled NO
    assert paper.realized_pnl(t) == pytest.approx(t["quantity"] * 0.09 - t["entry_fee"])


def test_one_position_per_contract():
    con = connect(":memory:")
    add_market(con, "KXCPI-27JAN-T0.3", 0.09, 0.11)
    paper.run_kalshi(con, NOW + timedelta(minutes=1), lambda p: 0.0, lambda e: None, 0.1)
    add_market(con, "KXCPI-27JAN-T0.3", 0.09, 0.11, recorded_at=NOW + timedelta(minutes=10))
    paper.run_kalshi(con, NOW + timedelta(minutes=11), lambda p: 0.0, lambda e: None, 0.1)
    assert con.execute("SELECT COUNT(*) FROM paper_trades WHERE strategy='kalshi_calibrated_fade_v1'").fetchone()[0] == 1


def test_calibration_model_shrinks_small_bins():
    rows = [{"mid": 0.12, "outcome": 0}] * 2
    p = paper.calibration_model(rows)
    assert 0.10 < p(0.12) < 0.12  # two misses only nudge the estimate down


def etf_db(months=15):
    con = connect(":memory:")
    days = pd.bdate_range("2025-09-01", periods=months * 21)
    syms = ["SPY", "EFA", "EEM", "VNQ", "IEF", "TLT", "GLD", "DBC", "SHY"]
    for i, d in enumerate(days):
        for j, s in enumerate(syms):
            # SPY rises, TLT falls, SHY flat-ish: trend holds SPY, not TLT
            price = 100 * (1 + (0.001 if s != "TLT" else -0.001) * i) if s != "SHY" else 100 + 0.0001 * i
            con.execute("INSERT INTO etf_prices VALUES (?,?,?)", (d.strftime("%Y-%m-%d"), s, price))
    return con, days


def test_etf_trend_starts_once_and_rebalances_once_per_month():
    con, days = etf_db()
    now = datetime(2026, 12, 18, tzinfo=timezone.utc)
    paper.run_etf(con, now)
    n1 = con.execute("SELECT COUNT(*) FROM paper_trades WHERE strategy='etf_trend_12m_v1'").fetchone()[0]
    paper.run_etf(con, now)  # same data, same month: nothing new
    n2 = con.execute("SELECT COUNT(*) FROM paper_trades WHERE strategy='etf_trend_12m_v1'").fetchone()[0]
    assert n1 == n2 > 0
    tickers = {r[0] for r in con.execute("SELECT ticker FROM paper_trades WHERE strategy='etf_trend_12m_v1'")}
    assert "SPY" in tickers and "TLT" not in tickers
    spy = con.execute("SELECT COUNT(*) FROM paper_trades WHERE strategy='etf_spy_hold_v1'").fetchone()[0]
    assert spy == 1


def test_etf_costs_are_inside_equity():
    con, _ = etf_db()
    paper.run_etf(con, datetime(2026, 12, 18, tzinfo=timezone.utc))
    trades = [dict(r) for r in con.execute("SELECT * FROM paper_trades WHERE strategy='etf_spy_hold_v1'")]
    t = trades[0]
    assert t["quantity"] * t["entry_price"] + t["entry_fee"] == pytest.approx(10_000)
    assert t["entry_fee"] == pytest.approx(10.0)  # 10 bp of $10,000
