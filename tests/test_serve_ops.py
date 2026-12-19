"""Local server safety checks, the pipeline run lock, and the operations facts."""

import http.client
import json
import sqlite3
import threading
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer

import pytest

import ops
import pipeline
import serve


class FakeRefresh(serve.Refresh):
    def __init__(self):
        super().__init__(cmd=["true"])
        self.calls = 0

    def _run(self):
        self.calls += 1
        with self.lock:
            self.running = False
            self.last_exit = 0
            self.last_finished = datetime.now(timezone.utc)


@pytest.fixture()
def server(tmp_path):
    dist, data = tmp_path / "dist", tmp_path / "data"
    (dist / "assets").mkdir(parents=True)
    data.mkdir()
    (dist / "index.html").write_text("<html>apex</html>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (data / "system.json").write_text('{"status":"ok"}')
    (tmp_path / "secret.txt").write_text("do not serve")
    refresh = FakeRefresh()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(refresh, 0, dist, data))
    port = httpd.server_address[1]
    httpd.RequestHandlerClass = serve.make_handler(refresh, port, dist, data)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield port, refresh
    httpd.shutdown()


def req(port, method, path, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(method, path, headers={"Host": f"localhost:{port}", **(headers or {})})
    r = c.getresponse()
    body = r.read()
    return r.status, dict(r.getheaders()), body


def test_serves_app_data_and_spa_routes(server):
    port, _ = server
    s, h, b = req(port, "GET", "/")
    assert s == 200 and b"apex" in b and h["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in h["Content-Security-Policy"]
    s, h, b = req(port, "GET", "/data/system.json")
    assert s == 200 and json.loads(b)["status"] == "ok" and h["Cache-Control"] == "no-store"
    s, _, b = req(port, "GET", "/paper/whatever")  # client-side route falls back to the app
    assert s == 200 and b"apex" in b
    assert req(port, "GET", "/data/missing.json")[0] == 404


def test_blocks_path_traversal_and_unknown_hosts(server):
    port, _ = server
    for path in ("/../secret.txt", "/data/../secret.txt", "/%2e%2e/secret.txt", "/data/%2e%2e/secret.txt"):
        s, _, b = req(port, "GET", path)
        assert b"do not serve" not in b
    s, _, _ = req(port, "GET", "/", headers={"Host": "evil.example:80"})
    assert s == 421


def test_refresh_needs_header_and_is_rate_limited(server):
    port, refresh = server
    s, _, b = req(port, "GET", "/api/status")
    st = json.loads(b)
    assert s == 200 and st["app"] == "apex" and st["refresh"]["allowed"] is True
    assert req(port, "POST", "/api/refresh")[0] == 403  # no CSRF header
    s, _, b = req(port, "POST", "/api/refresh", {"X-APEX-Request": "1"})
    assert s == 202 and json.loads(b)["started"] is True
    s, _, b = req(port, "POST", "/api/refresh", {"X-APEX-Request": "1"})
    assert s == 429 and "recently" in json.loads(b)["message"]


def test_proxied_requests_cannot_refresh(server):
    port, _ = server
    s, _, b = req(port, "POST", "/api/refresh", {"X-APEX-Request": "1", "Tailscale-User-Login": "someone@example.com"})
    assert s == 403
    s, _, b = req(port, "GET", "/api/status", {"X-Forwarded-For": "100.64.0.2"})
    assert json.loads(b)["refresh"]["allowed"] is False


def test_run_lock_blocks_a_second_run(tmp_path):
    path = tmp_path / ".pipeline.lock"
    with pipeline.RunLock(path):
        with pytest.raises(RuntimeError):
            with pipeline.RunLock(path):
                pass
    assert not path.exists()
    with pipeline.RunLock(path):  # released, so it can be taken again
        pass


def test_stale_lock_is_taken_over(tmp_path):
    import os
    path = tmp_path / ".pipeline.lock"
    path.write_text("old")
    old = datetime.now().timestamp() - 3600
    os.utime(path, (old, old))
    with pipeline.RunLock(path):
        assert path.read_text() != "old"


def test_nominal_next_run_is_7am_central():
    # 2026-12-18 05:00 UTC is 11 PM Dec 17 Central, so the next run is 7 AM Dec 18 Central = 13:00 UTC.
    nxt = ops.nominal_next_run(datetime(2026, 12, 18, 5, 0, tzinfo=timezone.utc))
    assert nxt == datetime(2026, 12, 18, 13, 0, tzinfo=timezone.utc)
    # Right after the run time it moves to the next day.
    nxt = ops.nominal_next_run(datetime(2026, 12, 18, 13, 1, tzinfo=timezone.utc))
    assert nxt == datetime(2026, 12, 19, 13, 0, tzinfo=timezone.utc)


def test_parse_schtasks_fields():
    text = "Folder: \\\nTaskName: \\APEX\nNext Run Time: 12/18/2026 7:00:00 AM\nStatus: Ready\nLast Result: 0\n"
    d = ops.parse_schtasks(text)
    assert d == {"Next Run Time": "12/18/2026 7:00:00 AM", "Status": "Ready", "Last Result": "0"}


def test_freshness_and_storage(tmp_path):
    con = sqlite3.connect(":memory:")
    con.executescript("""CREATE TABLE market_snapshots (recorded_at TEXT); CREATE TABLE nowcasts (recorded_at TEXT);
                         CREATE TABLE etf_prices (date TEXT); CREATE TABLE markets (close_time TEXT, result TEXT);
                         INSERT INTO market_snapshots VALUES ('2026-12-18T13:00:00Z');""")
    f = ops.freshness(con)
    assert f["kalshi_quotes"]["latest"] == "2026-12-18T13:00:00Z" and f["kalshi_quotes"]["cadence"] == "daily snapshot"
    assert f["etf_closes"]["latest"] is None
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "a.json").write_text("12345")
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "paper_trades_laptop.json").write_text("[]")
    s = ops.storage_status(tmp_path)
    assert s["raw"] == {"files": 1, "bytes": 5} and s["state"][0]["file"] == "paper_trades_laptop.json"
    assert s["backup"]["git_repo"] is False


def test_allowed_users_gate_proxied_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("APEX_ALLOWED_USERS", "me@example.com")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>apex</html>")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(FakeRefresh(), 0, dist, tmp_path))
    port = httpd.server_address[1]
    httpd.RequestHandlerClass = serve.make_handler(FakeRefresh(), port, dist, tmp_path)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        assert req(port, "GET", "/")[0] == 200  # direct on the laptop
        assert req(port, "GET", "/", {"Tailscale-User-Login": "me@example.com"})[0] == 200
        assert req(port, "GET", "/", {"Tailscale-User-Login": "other@example.com"})[0] == 403
        assert req(port, "GET", "/", {"X-Forwarded-For": "100.64.0.9"})[0] == 403
    finally:
        httpd.shutdown()


def test_evolution_run_endpoint_guarded(tmp_path):
    dist, data = tmp_path / "dist", tmp_path / "data"
    dist.mkdir()
    data.mkdir()
    refresh, evo = FakeRefresh(), FakeRefresh()
    evo.min_gap = 3600
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(refresh, 0, dist, data, evolution=evo))
    port = httpd.server_address[1]
    httpd.RequestHandlerClass = serve.make_handler(refresh, port, dist, data, evolution=evo)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        s, _, b = req(port, "GET", "/api/status")
        assert json.loads(b)["evolution"]["allowed"] is True
        assert req(port, "POST", "/api/evolution/run")[0] == 403  # no CSRF header
        s, _, b = req(port, "POST", "/api/evolution/run", {"X-APEX-Request": "1"})
        assert s == 202 and evo.calls == 1 and refresh.calls == 0
        s, _, b = req(port, "POST", "/api/evolution/run", {"X-APEX-Request": "1"})
        assert s == 429  # at most once an hour
        s, _, _ = req(port, "POST", "/api/evolution/run", {"X-APEX-Request": "1", "X-Forwarded-For": "1.2.3.4"})
        assert s == 403  # remote (proxied) requests can't start it
    finally:
        httpd.shutdown()
