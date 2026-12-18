from calibration import calibration_table


def test_buckets_and_rates():
    rows = [
        {"mid": 0.05, "outcome": 0},
        {"mid": 0.15, "outcome": 0},
        {"mid": 0.75, "outcome": 1},
        {"mid": 0.71, "outcome": 0},
        {"mid": 1.0, "outcome": 1},  # edge case: exactly 100%
    ]
    table = {t["bin"]: t for t in calibration_table(rows)}
    assert set(table) == {"0-10%", "10-20%", "70-80%", "90-100%"}
    assert table["70-80%"]["n"] == 2
    assert table["70-80%"]["observed"] == 0.5
    assert abs(table["70-80%"]["avg_forecast"] - 0.73) < 1e-9
    assert table["90-100%"]["n"] == 1
