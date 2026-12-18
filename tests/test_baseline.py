from datetime import datetime, timezone

import pytest

from baseline import history_before, parse_release, prob_above, strike_from_ticker


def test_strike_from_ticker_handles_all_formats():
    assert strike_from_ticker("KXCPI-26AUG-T0.3") == 0.3
    assert strike_from_ticker("KXCPI-26AUG-T-0.1") == -0.1
    assert strike_from_ticker("CPI-22AUG-TN0.4") == -0.4


def test_parse_release_handles_kalshi_text():
    assert parse_release(".9%") == 0.9
    assert parse_release("0.30") == 0.3
    assert parse_release("-0.1") == -0.1


def test_prob_above_respects_rounding():
    # Centered exactly on 0.35, "more than 0.3" needs a print of 0.4+, i.e. above 0.35: 50/50.
    assert prob_above(0.3, mu=0.35, sigma=0.2) == pytest.approx(0.5)
    assert prob_above(0.3, mu=2.0, sigma=0.1) == 0.99  # clipped


def test_history_never_includes_the_future():
    t = lambda d: datetime(2026, 1, d, tzinfo=timezone.utc)
    releases = [
        {"event": "A", "known_at": t(1), "value": 0.1},
        {"event": "B", "known_at": t(10), "value": 0.2},
        {"event": "C", "known_at": t(20), "value": 0.3},
    ]
    assert history_before(releases, t(10)) == [0.1]  # B became public AT t(10): not yet usable
    assert history_before(releases, t(21)) == [0.1, 0.2, 0.3]
