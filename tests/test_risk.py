from datetime import datetime, timedelta

from risk import Book, Proposal, check

NOW = datetime(2026, 12, 18, 12, 0)


def proposal(**kw):
    base = dict(ticker="KXCPI-26DEC-T0.2", event="KXCPI-26DEC", side="yes", contracts=10, price=0.40,
                quote_time=NOW, hypothesis="nowcast says 0.3", est_prob=0.50)
    base.update(kw)
    return Proposal(**base)


def test_good_trade_passes():
    assert check(proposal(), Book(equity=1000), NOW) == []


def test_position_too_big():
    assert any("position risk" in r for r in check(proposal(contracts=100), Book(equity=1000), NOW))


def test_event_cluster_limit_counts_existing_risk():
    book = Book(equity=1000, open_risk_by_event={"KXCPI-26DEC": 97})  # + 4.00 new = 101 > 100
    assert any("event risk" in r for r in check(proposal(), book, NOW))


def test_loss_stops_and_kill_switch():
    assert "daily loss stop hit" in check(proposal(), Book(equity=1000, pnl_today=-30), NOW)
    assert "weekly loss stop hit" in check(proposal(), Book(equity=1000, pnl_this_week=-60), NOW)
    assert "trading is halted (kill switch)" in check(proposal(), Book(equity=1000, halted=True), NOW)


def test_no_averaging_down():
    book = Book(equity=1000, open_positions={"KXCPI-26DEC-T0.2": {"side": "yes", "avg_price": 0.5, "mark": 0.4}})
    assert "averaging down into a losing position" in check(proposal(), book, NOW)


def test_stale_quote_and_negative_edge_rejected():
    assert "stale quote" in check(proposal(quote_time=NOW - timedelta(minutes=10)), Book(equity=1000), NOW)
    assert "expected value after fees is not positive" in check(proposal(est_prob=0.35), Book(equity=1000), NOW)
