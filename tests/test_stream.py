"""Continuous recorder: writes only changes, flags gaps and unusual moves, never trades."""

import json
from datetime import datetime, timedelta, timezone

import stream


class Resp:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def make_get(state):
    def get(url, params=None, timeout=None):
        if url.endswith("/orderbook"):
            return Resp({"orderbook_fp": {"yes_dollars": [["0.40", "10"]], "no_dollars": []}})
        s = (params or {}).get("series_ticker")
        ms = [dict(m) for m in state["markets"] if m["series"] == s]
        return Resp({"markets": ms, "cursor": ""})
    return get


def mk(ticker, series, bid, ask, close):
    return {"ticker": ticker, "series": series, "event_ticker": ticker.rsplit("-", 1)[0], "close_time": close,
            "status": "active", "yes_bid_dollars": f"{bid:.4f}", "yes_ask_dollars": f"{ask:.4f}", "volume_fp": "10"}


def test_only_changes_written_and_gaps_alerts(tmp_path):
    t0 = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    clock = {"t": t0}
    soon = (t0 + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    later = (t0 + timedelta(days=30)).isoformat().replace("+00:00", "Z")
    state = {"markets": [mk("KXCPI-27JAN-T0.3", "KXCPI", 0.40, 0.42, soon), mk("KXFED-27MAR-T4.00", "KXFED", 0.10, 0.12, later)]}
    rec = stream.Recorder(tmp_path, get=make_get(state), clock=lambda: clock["t"])
    first = rec.cycle()
    assert first["changed"] == 2 and first["near_close"] == 1 and first["books"] == 1
    clock["t"] += timedelta(minutes=1)
    assert rec.cycle()["changed"] == 0  # nothing moved: nothing written
    state["markets"][0] = mk("KXCPI-27JAN-T0.3", "KXCPI", 0.55, 0.57, soon)
    clock["t"] += timedelta(minutes=1)
    c = rec.cycle()
    assert c["changed"] == 1 and c["alerts"] == 1 and c["books"] == 0  # same book: not re-written
    clock["t"] += timedelta(minutes=30)  # laptop asleep
    rec.cycle()
    day = tmp_path / "2026-12-19"
    assert len((day / "quotes.jsonl").read_text().splitlines()) == 3
    gaps = [json.loads(x) for x in (tmp_path / "gaps.jsonl").read_text().splitlines()]
    assert len(gaps) == 1 and gaps[0]["seconds"] >= 1800
    assert json.loads((tmp_path / "status.json").read_text())["cycles"] == 4


def test_compress_old_days(tmp_path):
    d = tmp_path / "2026-12-18"
    d.mkdir()
    (d / "quotes.jsonl").write_text('{"a":1}\n')
    rec = stream.Recorder(tmp_path, get=None, clock=lambda: datetime(2026, 12, 19, tzinfo=timezone.utc))
    rec.compress_old_days()
    assert (d / "quotes.jsonl.gz").exists() and not (d / "quotes.jsonl").exists()


def test_recorder_has_no_order_code():
    src = open(stream.__file__, encoding="utf-8").read()
    assert "portfolio/orders" not in src and "requests.post" not in src


def test_trader_gets_fresh_quotes_and_errors_do_not_stop_recording(tmp_path):
    t0 = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    later = (t0 + timedelta(days=3)).isoformat().replace("+00:00", "Z")
    state = {"markets": [mk("KXFED-27JAN-T4.00", "KXFED", 0.10, 0.12, later)]}

    class T:
        seen = None

        def on_quotes(self, states, ts):
            T.seen = states
            raise RuntimeError("boom")
    rec = stream.Recorder(tmp_path, get=make_get(state), clock=lambda: t0, trader=T())
    out = rec.cycle()
    assert T.seen["KXFED-27JAN-T4.00"]["series"] == "KXFED" and out["auto_orders"] == 0
    assert "boom" in rec.status["trader_error"] and out["changed"] == 1
