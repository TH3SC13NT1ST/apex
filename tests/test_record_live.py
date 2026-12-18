from record_live import fetch_open_markets, latest_nowcasts


class FakeResp:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def test_fetch_follows_cursor_and_asks_only_for_open_markets():
    pages = [{"markets": [{"ticker": "A"}], "cursor": "p2"}, {"markets": [{"ticker": "B"}], "cursor": ""}]
    seen = []

    def fake_get(url, params, timeout):
        seen.append(params)
        return FakeResp(pages[len(seen) - 1])

    out = fetch_open_markets("KXFED", get=fake_get, sleep=lambda s: None)
    assert [m["ticker"] for m in out] == ["A", "B"]
    assert all(p["status"] == "open" for p in seen)
    assert [p.get("cursor") for p in seen] == [None, "p2"]


def chart(month, cpi_vals, actual_vals):
    labels = [{"label": f"12/0{i + 1}"} for i in range(len(cpi_vals))]
    return {
        "chart": {"subcaption": month},
        "categories": [{"category": labels}],
        "dataset": [
            {"seriesname": "CPI Inflation", "data": [{"value": v} for v in cpi_vals]},
            {"seriesname": "Core CPI Inflation", "data": [{"value": v} for v in cpi_vals]},
            {"seriesname": "Actual CPI Inflation", "data": [{"value": v} for v in actual_vals]},
        ],
    }


def test_latest_nowcasts_skips_released_months_and_takes_newest_value():
    charts = [
        chart("2026-11", ["0.1", "0.2"], ["", "0.3"]),  # already released
        chart("2026-12", ["0.1", "0.15", ""], ["", "", ""]),  # still open; newest non-blank is 0.15
    ]
    out = latest_nowcasts(charts)
    assert list(out) == ["2026-12"]
    assert out["2026-12"]["cpi"] == 0.15
    assert out["2026-12"]["cpi_label"] == "12/02"
    stale = latest_nowcasts([chart("2025-10", ["0.2"], [""])], min_month="2026-10")
    assert stale == {}  # never released, but too old to matter
