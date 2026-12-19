"""APEX local server: serves the built dashboard and a small, safe operations API.

    python src/serve.py                 # http://127.0.0.1:8765
    python src/serve.py --port 9000

Why not `vite preview`: preview serves a copy of the data frozen at build time, so the 7:00 AM
pipeline run didn't show up until the next rebuild, and a second launch failed on Vite's
command lock. This server reads the data files straight from web/public/data on every request,
and the launcher (scripts/serve_dashboard.cmd) reuses it when it is already running.

API
    GET  /api/status    {"app": "apex", ...} plus the state of the manual refresh
    POST /api/refresh   run the daily pipeline now (record + ingest + paper + research + export)
    POST /api/evolution/run   run the Evolution Engine's weekly research cycle now (same guards;
                        at most once an hour; it never touches the paper portfolios or raw data)

Safety
  * Binds to 127.0.0.1 by default. Nothing is reachable from other machines unless you
    deliberately put an authenticated tunnel (e.g. Tailscale Serve) in front of it.
  * Host-header allowlist (DNS-rebinding guard): localhost names plus APEX_ALLOWED_HOSTS.
  * Optional APEX_ALLOWED_USERS: behind Tailscale Serve, only these tailnet logins may read anything.
  * POST requires the custom header X-APEX-Request: 1, which a web page on another origin cannot
    send without a CORS preflight this server never approves (CSRF guard).
  * Manual refresh is loopback-only unless APEX_ALLOW_REMOTE_REFRESH=1, runs at most once at a
    time (the pipeline also takes data/.pipeline.lock), and at most once every 10 minutes.
  * The pipeline only reads public market data; it never places orders.
"""

import argparse
import json
import mimetypes
import os
import subprocess
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"
DATA = ROOT / "web" / "public" / "data"
LOG = ROOT / "logs" / "manual_refresh.log"
MIN_GAP_SECONDS = 600
APP_ID = "apex"

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/woff2", ".woff2")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
                               "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
}


class Refresh:
    """Runs the pipeline in a background process, one at a time."""

    def __init__(self, cmd: list[str] | None = None, log: Path | None = None, min_gap: int = MIN_GAP_SECONDS,
                 label: str = "refresh"):
        self.cmd = cmd or [sys.executable, "src/pipeline.py", "--record", "--etf"]
        self.log = log or LOG
        self.min_gap = min_gap
        self.label = label
        self.lock = threading.Lock()
        self.running = False
        self.last_started: datetime | None = None
        self.last_finished: datetime | None = None
        self.last_exit: int | None = None

    def state(self) -> dict:
        iso = lambda d: d.isoformat() if d else None  # noqa: E731
        return {"running": self.running, "last_started": iso(self.last_started),
                "last_finished": iso(self.last_finished), "last_exit": self.last_exit,
                "min_gap_seconds": self.min_gap}

    def start(self, now: datetime) -> tuple[bool, str]:
        with self.lock:
            if self.running:
                return False, f"A {self.label} is already running."
            if self.last_started and (now - self.last_started).total_seconds() < self.min_gap:
                wait = self.min_gap - (now - self.last_started).total_seconds()
                return False, f"Ran recently. Try again in {wait / 60:.0f} min."
            self.running = True
            self.last_started = now
        threading.Thread(target=self._run, daemon=True).start()
        return True, f"{self.label.capitalize()} started. Results appear in a minute or two."

    def _run(self):
        self.log.parent.mkdir(exist_ok=True)
        try:
            with open(self.log, "a", encoding="utf-8") as log:
                log.write(f"\n=== manual {self.label} {datetime.now(timezone.utc).isoformat()} ===\n")
                log.flush()
                code = subprocess.call(self.cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        except OSError:
            code = -1
        with self.lock:
            self.running = False
            self.last_exit = code
            self.last_finished = datetime.now(timezone.utc)


def allowed_hosts(port: int) -> set[str]:
    names = {"localhost", "127.0.0.1", "[::1]"}
    extra = {h.strip().lower() for h in os.environ.get("APEX_ALLOWED_HOSTS", "").split(",") if h.strip()}
    return {f"{n}:{port}" for n in names} | names | extra


def safe_path(base: Path, rel: str) -> Path | None:
    """Resolve `rel` under `base`, refusing anything that escapes it."""
    target = (base / rel.lstrip("/")).resolve()
    try:
        target.relative_to(base.resolve())
    except ValueError:
        return None
    return target


def evolution_runner() -> "Refresh":
    return Refresh(cmd=[sys.executable, "src/evolve.py", "run", "--manual"], log=ROOT / "logs" / "evolution.log",
                   min_gap=3600, label="research cycle")


def make_handler(refresh: Refresh, port: int, dist: Path = DIST, data: Path = DATA, evolution: "Refresh | None" = None):
    hosts = allowed_hosts(port)
    remote_refresh = os.environ.get("APEX_ALLOW_REMOTE_REFRESH") == "1"
    # Optional second check behind Tailscale Serve: only these tailnet logins may read the site.
    users = {u.strip().lower() for u in os.environ.get("APEX_ALLOWED_USERS", "").split(",") if u.strip()}

    class Handler(BaseHTTPRequestHandler):
        server_version = "APEX"
        sys_version = ""

        def log_message(self, fmt, *args):  # keep the console quiet; errors still print
            pass

        def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, code: int, obj: dict):
            self._send(code, json.dumps(obj).encode(), "application/json")

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").lower()
            if host not in hosts:
                self._json(421, {"error": "unknown host"})
                return False
            if users:
                proxied = any(self.headers.get(h) for h in ("X-Forwarded-For", "Forwarded", "Tailscale-User-Login"))
                login = (self.headers.get("Tailscale-User-Login") or "").lower()
                if proxied and login not in users:
                    self._json(403, {"error": "not an allowed user"})
                    return False
            return True

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if not self._host_ok():
                return
            path = unquote(urlparse(self.path).path)
            if path == "/api/status":
                return self._json(200, {"app": APP_ID, "time": datetime.now(timezone.utc).isoformat(),
                                        "refresh": {**refresh.state(), "allowed": self._may_refresh()},
                                        "evolution": ({**evolution.state(), "allowed": self._may_refresh()}
                                                      if evolution else None)})
            if path.startswith("/api/"):
                return self._json(404, {"error": "not found"})
            if path.startswith("/data/"):
                f = safe_path(data, path[len("/data/"):])
                cache = "no-store"
            else:
                f = safe_path(dist, path if path != "/" else "index.html")
                cache = "public, max-age=31536000, immutable" if path.startswith("/assets/") else "no-cache"
            if f is None:
                return self._json(403, {"error": "forbidden"})
            if not f.is_file():
                if path.startswith("/data/") or "." in path.rsplit("/", 1)[-1]:
                    return self._json(404, {"error": "not found"})
                f, cache = dist / "index.html", "no-cache"  # client-side route
                if not f.is_file():
                    return self._send(503, b"The dashboard isn't built yet: run `npm run build` in web/.",
                                      "text/plain; charset=utf-8")
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/json", "text/javascript"):
                ctype += "; charset=utf-8"
            self._send(200, f.read_bytes(), ctype, cache)

        def _may_refresh(self) -> bool:
            # A request relayed by a local proxy (e.g. Tailscale Serve) arrives from 127.0.0.1 too,
            # so forwarded requests count as remote.
            proxied = any(self.headers.get(h) for h in ("X-Forwarded-For", "Forwarded", "Tailscale-User-Login"))
            local = self.client_address[0] in ("127.0.0.1", "::1") and not proxied
            return remote_refresh or local

        def do_POST(self):
            if not self._host_ok():
                return
            path = urlparse(self.path).path
            runner = {"/api/refresh": refresh, "/api/evolution/run": evolution}.get(path)
            if runner is None:
                return self._json(404, {"error": "not found"})
            if self.headers.get("X-APEX-Request") != "1":
                return self._json(403, {"error": "missing X-APEX-Request header"})
            if not self._may_refresh():
                return self._json(403, {"error": "manual refresh is only allowed from this computer"})
            ok, msg = runner.start(datetime.now(timezone.utc))
            self._json(202 if ok else 429, {"started": ok, "message": msg, "refresh": runner.state()})

    return Handler


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Serve the APEX dashboard locally.")
    ap.add_argument("--port", type=int, default=int(os.environ.get("APEX_PORT", "8765")))
    ap.add_argument("--host", default=os.environ.get("APEX_HOST", "127.0.0.1"))
    a = ap.parse_args(argv)
    os.chdir(ROOT)
    server = ThreadingHTTPServer((a.host, a.port), make_handler(Refresh(), a.port, evolution=evolution_runner()))
    print(f"APEX is running at http://localhost:{a.port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
