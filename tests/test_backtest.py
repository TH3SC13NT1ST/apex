import pandas as pd
import pytest

from backtest import fixed_weights, run, trend_weights


def make_prices():
    idx = pd.date_range("2020-01-31", periods=4, freq="ME")
    return pd.DataFrame({"A": [100, 110, 99, 108.9], "SHY": [100, 100, 100, 100]}, index=idx)


def test_weights_earn_next_months_return_not_this_months():
    p = make_prices()
    # Hold A in month 1 only (decided at its end). It should earn month 2's return (-10%), not month 1's (+10%).
    w = pd.DataFrame({"A": [0.0, 1.0, 0.0, 0.0], "SHY": [1.0, 0.0, 1.0, 1.0]}, index=p.index)
    r = run(p, w, cost=0.0)
    assert r.iloc[1] == pytest.approx(-0.10)  # month 2
    assert r.iloc[0] == pytest.approx(0.0)  # month 1: was in cash


def test_costs_are_charged_on_turnover():
    p = make_prices()
    w = pd.DataFrame({"A": [0.0, 1.0, 1.0, 1.0], "SHY": [1.0, 0.0, 0.0, 0.0]}, index=p.index)
    r = run(p, w, cost=0.01)
    # Switching 100% cash -> 100% A trades 2.0 (sell 1, buy 1), costs 2% that month.
    assert r.iloc[1] == pytest.approx(-0.10 - 0.02)


def test_trend_holds_only_assets_that_beat_cash():
    idx = pd.date_range("2020-01-31", periods=14, freq="ME")
    p = pd.DataFrame({"UP": range(100, 114), "DOWN": range(114, 100, -1), "SHY": [100] * 14}, index=idx)
    w = trend_weights(p)
    assert list(w.index) == list(idx[12:])  # needs 12 months of history first
    assert (w["UP"] == 0.5).all() and (w["DOWN"] == 0).all() and (w["SHY"] == 0.5).all()


def test_fixed_weights_sum_to_one():
    w = fixed_weights(make_prices(), {"A": 0.6, "SHY": 0.4})
    assert (w.sum(axis=1) == 1).all()
