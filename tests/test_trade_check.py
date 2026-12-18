import pytest

from trade_check import taker_fee, trade


def test_taker_fee_examples():
    assert taker_fee(0.50) == 0.02  # 0.07 * 0.25 = 1.75 cents -> rounds up to 2
    assert taker_fee(0.90) == 0.01  # 0.63 cents -> 1
    assert taker_fee(0.99) == 0.01  # 0.07 cents -> still 1 cent minimum


def test_trade_pnl_uses_the_right_price_for_each_side():
    row = {"event_ticker": "E", "yes_bid": 0.10, "yes_ask": 0.12, "outcome": 0}
    no = trade(row, "no")  # pay 1 - 0.10 = 0.90, fee 1 cent, win 1.00
    assert no["pnl"] == pytest.approx(1 - 0.90 - 0.01)
    yes = trade(row, "yes")  # pay 0.12, fee 1 cent, lose
    assert yes["pnl"] == pytest.approx(-0.12 - 0.01)
