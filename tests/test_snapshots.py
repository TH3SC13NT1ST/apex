"""Point-in-time tests: the price we use must have been known at as_of."""

from snapshots import brier, price_at


def candle(end_ts, bid, ask):
    return {"end_period_ts": end_ts, "yes_bid": {"close": bid}, "yes_ask": {"close": ask}}


CANDLES = [candle(1000, "0.40", "0.44"), candle(2000, "0.60", "0.64"), candle(3000, "0.90", "0.94")]


def test_uses_last_finished_candle():
    snap = price_at(CANDLES, as_of_ts=2500)
    assert snap["candle_end_ts"] == 2000
    assert abs(snap["mid"] - 0.62) < 1e-9


def test_never_uses_a_future_candle():
    for as_of in [999, 1000, 1500, 2999, 3000, 5000]:
        snap = price_at(CANDLES, as_of)
        if snap is not None:
            assert snap["candle_end_ts"] <= as_of


def test_none_when_nothing_known_yet():
    assert price_at(CANDLES, as_of_ts=500) is None


def test_none_when_order_book_empty():
    assert price_at([candle(1000, "0.00", "0.00")], as_of_ts=1000) is None


def test_brier_known_values():
    assert brier([{"mid": 0.5, "outcome": 1}, {"mid": 0.5, "outcome": 0}]) == 0.25
    assert brier([{"mid": 1.0, "outcome": 1}]) == 0.0
