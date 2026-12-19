"""Append-only, hash-chained record store for everything the Evolution Engine learns.

Each stream (experiments, mistakes, knowledge, models, cycles, diagnostics, approvals, audit,
predictions) is one JSON Lines file in data/evolution/ledger/. Records are only ever appended:
a correction is a new record that points at the old one, never an edit. Every record carries
the SHA-256 of the previous record in its stream, so any edit or deletion of past results breaks
the chain and `verify()` reports exactly where. That is how "never modify evaluation results to
look better" is enforced rather than just promised.

data/ is git-ignored (the GitHub repo is public), so the ledger stays on this machine and in the
private data backup.
"""

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("data/evolution")
GENESIS = "0" * 64
STREAMS = ("experiments", "mistakes", "knowledge", "models", "cycles", "diagnostics", "approvals", "audit",
           "predictions", "ideas", "orders", "settlements")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _hash(prev: str, body: dict) -> str:
    return hashlib.sha256((prev + _canon(body)).encode("utf-8")).hexdigest()


class Ledger:
    def __init__(self, root: Path | str = ROOT):
        self.root = Path(root)
        self.dir = self.root / "ledger"
        self._tail: dict[str, str] = {}
        self._cache: dict[str, list[dict]] = {}

    # ---------- reading ----------

    def path(self, stream: str) -> Path:
        if stream not in STREAMS:
            raise ValueError(f"unknown stream {stream!r}")
        return self.dir / f"{stream}.jsonl"

    def read(self, stream: str) -> list[dict]:
        if stream in self._cache:
            return self._cache[stream]
        p = self.path(stream)
        out = []
        if p.exists():
            with p.open(encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        out.append(json.loads(line))
        self._cache[stream] = out
        return out

    def latest(self, stream: str, key: str = "id") -> dict[str, dict]:
        """Newest record per key: the current state of each item (later records supersede earlier)."""
        out = {}
        for r in self.read(stream):
            if key in r:
                out[r[key]] = r
        return out

    def keys(self, stream: str, key: str) -> set:
        return {r.get(key) for r in self.read(stream)}

    # ---------- writing ----------

    def append(self, stream: str, record: dict) -> dict:
        p = self.path(stream)
        p.parent.mkdir(parents=True, exist_ok=True)
        if stream not in self._tail:
            rows = self.read(stream)
            self._tail[stream] = rows[-1]["hash"] if rows else GENESIS
        body = {k: v for k, v in record.items() if k not in ("hash", "prev")}
        body.setdefault("recorded_at", now_iso())
        prev = self._tail[stream]
        full = {**body, "prev": prev, "hash": _hash(prev, body)}
        with p.open("a", encoding="utf-8") as f:
            f.write(_canon(full) + "\n")
            f.flush()
            os.fsync(f.fileno())
        self._tail[stream] = full["hash"]
        self._cache.setdefault(stream, []).append(full)
        return full

    def append_once(self, stream: str, record: dict, key: str) -> dict | None:
        """Append unless a record with the same value of `key` already exists (idempotent reruns)."""
        if record[key] in self.keys(stream, key):
            return None
        return self.append(stream, record)

    def audit(self, actor: str, action: str, detail: dict | None = None) -> dict:
        return self.append("audit", {"actor": actor, "action": action, "detail": detail or {}})

    # ---------- integrity ----------

    def verify(self) -> dict[str, dict]:
        """Recompute every chain. Returns {stream: {"ok": bool, "records": n, "broken_at": line or None}}."""
        out = {}
        for s in STREAMS:
            p = self.path(s)
            prev, n, broken = GENESIS, 0, None
            if p.exists():
                with p.open(encoding="utf-8") as f:
                    for i, line in enumerate(f, 1):
                        if not line.strip():
                            continue
                        n += 1
                        try:
                            r = json.loads(line)
                        except json.JSONDecodeError:
                            broken = i
                            break
                        body = {k: v for k, v in r.items() if k not in ("hash", "prev")}
                        if r.get("prev") != prev or r.get("hash") != _hash(prev, body):
                            broken = i
                            break
                        prev = r["hash"]
            out[s] = {"ok": broken is None, "records": n, "broken_at": broken}
        return out

    def backup(self, label: str | None = None, keep: int = 12) -> Path | None:
        """Copy the whole ledger to data/evolution/backups/<stamp>/ and keep the newest `keep` copies."""
        if not self.dir.exists():
            return None
        stamp = label or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dest = self.root / "backups" / stamp
        shutil.copytree(self.dir, dest, dirs_exist_ok=True)
        copies = sorted((self.root / "backups").iterdir())
        for old in copies[:-keep]:
            shutil.rmtree(old, ignore_errors=True)
        return dest
