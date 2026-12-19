from datetime import datetime, timezone

import catch_up


def utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def test_missed_only_after_7am_central_without_a_run():
    runs = [{"run_at": "2026-12-18T17:16:56+00:00"}]
    assert catch_up.missed(utc("2026-12-19T12:30:00"), runs) is False  # 6:30 AM Central: not due yet
    assert catch_up.missed(utc("2026-12-19T15:00:00"), runs) is True   # 9:00 AM, no run today
    runs.append({"run_at": "2026-12-19T13:00:05+00:00"})               # ran at 7:00 AM
    assert catch_up.missed(utc("2026-12-19T15:00:00"), runs) is False
    assert catch_up.missed(utc("2026-12-19T15:00:00"), []) is True
