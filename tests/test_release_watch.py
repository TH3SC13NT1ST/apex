import json
from datetime import datetime, timedelta, timezone

import release_watch as rw

CLOSE = datetime(2027, 1, 13, 13, 29, tzinfo=timezone.utc)
CLOSES = [("KXCPI", "KXCPI-26DEC", CLOSE), ("KXCPICORE", "KXCPICORE-26DEC", CLOSE - timedelta(minutes=4)),
          ("KXFED", "KXFED-27JAN", datetime(2027, 1, 27, 18, 55, tzinfo=timezone.utc))]


def test_window_is_the_two_hours_before_close():
    assert rw.active_events(CLOSE - timedelta(hours=3), CLOSES) == []
    got = rw.active_events(CLOSE - timedelta(minutes=30), CLOSES)
    assert [e for _, e, _ in got] == ["KXCPI-26DEC", "KXCPICORE-26DEC"]
    assert rw.active_events(CLOSE, CLOSES) == []  # closed: nothing left to record


class Resp:
    def __init__(self, body, ok=True):
        self.body, self.ok = body, ok

    def raise_for_status(self):
        if not self.ok:
            raise rw.requests.HTTPError("boom")

    def json(self):
        return self.body


def test_record_saves_one_file_per_event_and_keeps_going_after_a_failure(tmp_path):
    calls = []

    def get(url, params, timeout):
        calls.append(params)
        assert "event_ticker" in params and params["status"] == "open"
        return Resp({"markets": [{"ticker": "X", "yes_bid": 1}]}, ok=params["event_ticker"] != "KXCPICORE-26DEC")

    now = CLOSE - timedelta(minutes=30)
    out = rw.record(now, rw.active_events(now, CLOSES), get, tmp_path)
    assert out["KXCPI-26DEC"] == 1 and out["KXCPICORE-26DEC"].startswith("failed")
    files = list(tmp_path.rglob("*.json"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text())
    assert saved["minutes_to_close"] == 30.0 and saved["markets"][0]["ticker"] == "X"
