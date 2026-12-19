import json
from datetime import datetime, timezone

import health


NOW = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)  # 9:00 AM Central


def test_recorder_fresh_and_stale(tmp_path):
    (tmp_path / "stream").mkdir()
    f = tmp_path / "stream" / "status.json"
    f.write_text(json.dumps({"last_ok": "2026-12-20T14:58:00+00:00", "markets": 400}))
    assert health.check_recorder(NOW, tmp_path)[0]
    f.write_text(json.dumps({"last_ok": "2026-12-20T14:40:00+00:00"}))
    ok, text = health.check_recorder(NOW, tmp_path)
    assert not ok and "20 min" in text
    assert not health.check_recorder(NOW, tmp_path / "missing")[0]


def test_daily_due_after_745_central(tmp_path):
    early = datetime(2026, 12, 20, 13, 30, tzinfo=timezone.utc)  # 7:30 AM Central
    assert health.check_daily(early, tmp_path)[0]
    assert not health.check_daily(NOW, tmp_path)[0]
    (tmp_path / "daily_last.json").write_text(json.dumps({"date": "2026-12-19", "exit": 0}))
    assert not health.check_daily(NOW, tmp_path)[0]
    (tmp_path / "daily_last.json").write_text(json.dumps({"date": "2026-12-20", "exit": 1}))
    assert not health.check_daily(NOW, tmp_path)[0]
    (tmp_path / "daily_last.json").write_text(json.dumps({"date": "2026-12-20", "exit": 3}))
    assert health.check_daily(NOW, tmp_path)[0]


def test_alerts_only_on_change():
    prev = {"recorder": True, "daily": False}
    res = {"recorder": (False, "down"), "daily": (False, "missed"), "disk": (True, "ok")}
    assert health.transitions(prev, res) == [("recorder", False, "down")]
    assert health.transitions({"recorder": False}, {"recorder": (True, "ok")}) == [("recorder", True, "ok")]


def test_notify_needs_topic(monkeypatch):
    sent = []
    monkeypatch.delenv("APEX_NTFY_TOPIC", raising=False)
    assert not health.notify("t", "m", post=lambda *a, **k: sent.append(a))
    monkeypatch.setenv("APEX_NTFY_TOPIC", "apex-test")
    assert health.notify("t", "m", post=lambda url, **k: sent.append(url))
    assert sent == ["https://ntfy.sh/apex-test"]


def test_failed_units_reported():
    class R:
        def __init__(self, rc): self.returncode = rc
    ok, text = health.check_units(run=lambda cmd, **k: R(0 if cmd[-1] == "apex-daily" else 1))
    assert not ok and text == "failed: apex-daily"
