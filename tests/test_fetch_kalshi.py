"""Tests that run offline: we replace requests.get with a fake."""

import fetch_kalshi


class FakeResponse:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self._body


def test_follows_cursor_until_empty(monkeypatch):
    pages = [
        {"markets": [{"ticker": "A"}, {"ticker": "B"}], "cursor": "page2"},
        {"markets": [{"ticker": "C"}], "cursor": ""},
    ]
    seen_cursors = []

    def fake_get(url, params, timeout):
        seen_cursors.append(params.get("cursor"))
        return FakeResponse(pages.pop(0))

    monkeypatch.setattr(fetch_kalshi.requests, "get", fake_get)
    monkeypatch.setattr(fetch_kalshi.time, "sleep", lambda s: None)

    markets = fetch_kalshi.fetch_historical_markets("KXCPI")

    assert [m["ticker"] for m in markets] == ["A", "B", "C"]
    assert seen_cursors == [None, "page2"]
