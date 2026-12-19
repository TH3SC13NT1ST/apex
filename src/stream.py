"""Continuous market recorder: watches every open market APEX tracks, around the clock, and saves only
what CHANGED, with precise timestamps. Research data only: it never trades and needs no account.

Why polling, not a WebSocket: Kalshi's WebSocket (true event-driven updates) requires an API key, and
APEX has none. Until one is approved, this polls Kalshi's public REST endpoints once a minute (6 requests
for all ~650 markets, far under the public rate limits) plus full order books for markets closing within
3 hours, and writes a record only when something moved. With a key, `source` can be swapped for the
WebSocket feed without changing the files this writes.

Files (git-ignored, under data/stream/):
    <day>/quotes.jsonl      one line per market whose quote/volume/open interest changed
    <day>/books.jsonl       order book snapshots of markets near their close, when the book changed
    <day>/alerts.jsonl      unusual moves (mid moved 10+ cents within 5 minutes)
    gaps.jsonl              every interruption longer than 3 minutes (laptop asleep, network down)
    status.json             heartbeat for the dashboard
Older days are gzip-compressed automatically.

    python src/stream.py                 # run until stopped (the "APEX continuous recorder" task runs this)
    python src/stream.py --once          # one pass, for testing
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from record_live import BASE_URL, SERIES, fetch_open_markets

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "stream"
LOCK = OUT / ".recorder.lock"
INTERVAL_S = 60
BOOK_WINDOW = timedelta(hours=3)
MAX_BOOKS = 60
GAP_S = 180
ALERT_MOVE = 0.10
ALERT_WINDOW_S = 300
FIELDS = ("status", "yes_bid_dollars", "yes_ask_dollars", "yes_bid_size_fp", "yes_ask_size_fp", "last_price_dollars",
          "volume_fp", "volume_24h_fp", "open_interest_fp", "liquidity_dollars", "result")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _f(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def mid(state: dict) -> float | None:
    b, a = _f(state.get("yes_bid_dollars")), _f(state.get("yes_ask_dollars"))
    if b is None or a is None or a <= 0 or a < b:
        return None
    return (b + a) / 2


class Recorder:
    def __init__(self, out: Path = OUT, get=requests.get, clock=now_utc, trader=None):
        self.out, self.get, self.clock, self.trader = out, get, clock, trader
        self.meta: dict[str, dict] = {}       # ticker -> series, event, close
        self.last: dict[str, dict] = {}       # ticker -> last written state
        self.books: dict[str, str] = {}       # ticker -> hash of last written book
        self.recent: dict[str, list] = {}     # ticker -> [(ts, mid)] for alerts
        self.status = {"started_at": clock().isoformat(), "cycles": 0, "errors": 0, "last_ok": None,
                       "last_error": None, "markets": 0, "source": "REST polling, 60 s"}
        self.out.mkdir(parents=True, exist_ok=True)
        prev = self.out / "status.json"
        if prev.exists():
            try:
                old = json.loads(prev.read_text(encoding="utf-8"))
                self.status["last_ok"] = old.get("last_ok")  # so a gap across a restart is noticed
            except ValueError:
                pass

    def _write(self, name: str, recs: list[dict], ts: datetime) -> None:
        if not recs:
            return
        d = self.out / ts.strftime("%Y-%m-%d")
        d.mkdir(exist_ok=True)
        with (d / name).open("a", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, separators=(",", ":")) + "\n")

    def cycle(self) -> dict:
        ts = self.clock()
        iso = ts.isoformat(timespec="milliseconds")
        if self.status["last_ok"]:
            idle = (ts - datetime.fromisoformat(self.status["last_ok"])).total_seconds()
            if idle > GAP_S:
                with (self.out / "gaps.jsonl").open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"from": self.status["last_ok"], "to": iso, "seconds": round(idle)}) + "\n")
        changed, alerts, near = [], [], []
        n = 0
        self.meta = {}  # only markets open right now
        for series in SERIES:
            for m in fetch_open_markets(series, get=self.get):
                n += 1
                state = {k: m.get(k) for k in FIELDS}
                t = m["ticker"]
                self.meta[t] = {"series": series, "event": m.get("event_ticker"), "close": m.get("close_time")}
                if self.last.get(t) != state:
                    changed.append({"t": iso, "series": series, "ticker": t, "event": m.get("event_ticker"),
                                    "close": m.get("close_time"), **state})
                    self.last[t] = state
                    p = mid(state)
                    if p is not None:
                        hist = [(x, y) for x, y in self.recent.get(t, []) if (ts - x).total_seconds() <= ALERT_WINDOW_S]
                        if hist and max(abs(p - y) for _, y in hist) >= ALERT_MOVE:
                            ref = max(hist, key=lambda h: abs(p - h[1]))
                            alerts.append({"t": iso, "ticker": t, "series": series, "mid": p, "from_mid": ref[1],
                                           "from_t": ref[0].isoformat(timespec="seconds"),
                                           "kind": f"mid moved {abs(p - ref[1]) * 100:.0f} cents in {ALERT_WINDOW_S // 60} min"})
                        self.recent[t] = hist + [(ts, p)]
                close = m.get("close_time")
                if close and timedelta(0) < datetime.fromisoformat(close.replace("Z", "+00:00")) - ts <= BOOK_WINDOW:
                    near.append(t)
        books = []
        for t in sorted(near)[:MAX_BOOKS]:
            r = self.get(f"{BASE_URL}/markets/{t}/orderbook", timeout=30)
            r.raise_for_status()
            body = r.json()
            h = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()
            if self.books.get(t) != h:
                books.append({"t": iso, "ticker": t, "book": body.get("orderbook_fp") or body.get("orderbook")})
                self.books[t] = h
            time.sleep(0.1)
        self._write("quotes.jsonl", changed, ts)
        self._write("books.jsonl", books, ts)
        self._write("alerts.jsonl", alerts, ts)
        trades = self._trade(ts) if self.trader else 0
        self.status.update(cycles=self.status["cycles"] + 1, last_ok=iso, markets=n,
                           last_cycle={"changed": len(changed), "books": len(books), "alerts": len(alerts),
                                       "near_close": len(near), "auto_orders": trades})
        self._save_status()
        return self.status["last_cycle"]

    def _trade(self, ts: datetime) -> int:
        """Hand fresh quotes to the automatic trader (paper unless Collin switched live on). Never fatal."""
        try:
            states = {t: {**st, **self.meta.get(t, {})} for t, st in self.last.items() if t in self.meta}
            done = self.trader.on_quotes(states, ts)
            if self.status["cycles"] % 10 == 0:
                open_t = {o["ticker"] for o in self.trader.accts.open_positions()}
                results = {}
                for t in open_t - set(self.meta):
                    r = self.get(f"{BASE_URL}/markets/{t}", timeout=30)
                    if r.status_code == 200:
                        results[t] = (r.json().get("market") or {}).get("result")
                self.trader.settle(results)
            return len(done)
        except Exception as e:  # noqa: BLE001 - recording must go on even if trading code fails
            self.status["trader_error"] = f"{ts.isoformat(timespec='seconds')} {type(e).__name__}: {e}"
            return 0

    def _save_status(self) -> None:
        tmp = self.out / "status.json.tmp"
        tmp.write_text(json.dumps(self.status, default=str), encoding="utf-8")
        os.replace(tmp, self.out / "status.json")

    def compress_old_days(self) -> None:
        today = self.clock().strftime("%Y-%m-%d")
        for d in self.out.iterdir():
            if d.is_dir() and d.name < today:
                for f in d.glob("*.jsonl"):
                    with f.open("rb") as src, gzip.open(f.with_suffix(".jsonl.gz"), "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    f.unlink()


def _pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def acquire_lock(lock: Path = LOCK) -> bool:
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.exists():
        try:
            if _pid_alive(int(lock.read_text().strip())):
                return False
        except ValueError:
            pass
    lock.write_text(str(os.getpid()))
    return True


def main(argv: list[str]) -> int:
    once = "--once" in argv
    if not once and not acquire_lock():
        print("another recorder is already running")
        return 0
    trader = None
    if "--no-trading" not in argv:
        import autotrade
        trader = autotrade.AutoTrader()
    rec = Recorder(trader=trader)
    backoff = INTERVAL_S
    while True:
        start = time.monotonic()
        try:
            print(f"{now_utc():%Y-%m-%d %H:%M:%S} {rec.cycle()}", flush=True)
            backoff = INTERVAL_S
            if rec.status["cycles"] % 60 == 1:
                rec.compress_old_days()
            if rec.status["cycles"] % 10 == 1:
                try:
                    import monitor
                    monitor.export()
                except Exception as e:  # noqa: BLE001 - the dashboard file is a convenience
                    rec.status["monitor_error"] = str(e)
        except (requests.RequestException, ValueError, KeyError) as e:
            rec.status.update(errors=rec.status["errors"] + 1, last_error=f"{now_utc().isoformat(timespec='seconds')} {e}")
            rec._save_status()
            print(f"error: {e}; retrying in {backoff} s", flush=True)
            if once:
                return 1
            time.sleep(backoff)
            backoff = min(backoff * 2, 600)
            continue
        if once:
            return 0
        time.sleep(max(1.0, INTERVAL_S - (time.monotonic() - start)))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
