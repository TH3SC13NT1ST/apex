"""Builds web/public/data/monitor.json for the dashboard's Live monitor page, from the continuous
recorder's files (data/stream/), the automatic trader's log (data/autotrade/) and the Evolution Engine.
Read-only on all of them. The recorder calls this every 10 minutes; `python src/monitor.py` runs it once.
"""
from __future__ import annotations

import gzip
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STREAM = ROOT / "data" / "stream"
OUT_DIR = ROOT / "web" / "public" / "data"


def _lines(path: Path) -> list[dict]:
    if path.exists():
        f = path.open(encoding="utf-8")
    elif path.with_suffix(".jsonl.gz").exists():
        f = gzip.open(path.with_suffix(".jsonl.gz"), "rt", encoding="utf-8")
    else:
        return []
    with f:
        out = []
        for line in f:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass  # a line cut off by a crash
        return out


def _mid(r: dict) -> float | None:
    try:
        b, a = float(r["yes_bid_dollars"]), float(r["yes_ask_dollars"])
    except (KeyError, TypeError, ValueError):
        return None
    return (a + b) / 2 if 0 < a and b <= a else None


def uptime(gaps: list[dict], status: dict, now: datetime, hours: int = 24) -> dict:
    """Share of the last `hours` covered, from the recorder's start and its logged gaps."""
    start = now - timedelta(hours=hours)
    down = 0.0
    for g in gaps:
        a, b = datetime.fromisoformat(g["from"]), datetime.fromisoformat(g["to"])
        a, b = max(a, start), min(b, now)
        if b > a:
            down += (b - a).total_seconds()
    first = datetime.fromisoformat(status["started_at"]) if status.get("started_at") else now
    first_ever = min([datetime.fromisoformat(g["from"]) for g in gaps] + [first])
    covered_from = max(start, first_ever)
    span = (now - covered_from).total_seconds()
    last_ok = datetime.fromisoformat(status["last_ok"]) if status.get("last_ok") else None
    if last_ok and (now - last_ok).total_seconds() > 180:
        down += (now - max(last_ok, start)).total_seconds()  # currently down
    return {"hours": hours, "share": max(0.0, 1 - down / span) if span > 0 else None,
            "since": covered_from.isoformat(timespec="seconds"), "down_minutes": round(down / 60)}


def build(now: datetime | None = None, stream: Path = STREAM) -> dict:
    now = now or datetime.now(timezone.utc)
    status = json.loads((stream / "status.json").read_text(encoding="utf-8")) if (stream / "status.json").exists() else {}
    gaps = _lines(stream / "gaps.jsonl")
    days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in (1, 0)]
    quotes = [q for d in days for q in _lines(stream / d / "quotes.jsonl")]
    alerts = [a for d in days for a in _lines(stream / d / "alerts.jsonl")]
    cutoff = (now - timedelta(hours=24)).isoformat()
    recent = [q for q in quotes if q["t"] >= cutoff]
    by_hour: dict[str, int] = {}
    first_mid, last = {}, {}
    for q in quotes:
        if q["t"] >= cutoff:
            h = q["t"][:13]
            by_hour[h] = by_hour.get(h, 0) + 1
        m = _mid(q)
        if m is None:
            continue
        if q["t"] < cutoff or q["ticker"] not in first_mid:
            first_mid[q["ticker"]] = (m, q)
        last[q["ticker"]] = (m, q)
    movers = []
    for t, (m1, q1) in last.items():
        m0 = first_mid.get(t, (m1, q1))[0]
        if abs(m1 - m0) >= 0.02:
            movers.append({"ticker": t, "series": q1.get("series"), "close": q1.get("close"), "from_mid": m0, "mid": m1,
                           "change": m1 - m0, "volume_24h": q1.get("volume_24h_fp"), "at": q1["t"]})
    movers.sort(key=lambda x: -abs(x["change"]))
    latest = list(last.values())
    near = sorted([{"ticker": t, "series": q.get("series"), "close": q.get("close"), "mid": m,
                    "bid": q.get("yes_bid_dollars"), "ask": q.get("yes_ask_dollars"), "updated": q["t"]}
                   for m, q in latest if q.get("close") and now.isoformat() < q["close"].replace("Z", "+00:00")
                   <= (now + timedelta(hours=48)).isoformat()], key=lambda x: x["close"])
    out = {
        "generated_at": now.isoformat(timespec="seconds"),
        "recorder": {**status, "uptime_24h": uptime(gaps, status, now, 24), "uptime_7d": uptime(gaps, status, now, 168),
                     "gaps": gaps[-20:][::-1]},
        "updates_24h": len(recent), "updates_by_hour": [{"hour": h, "n": n} for h, n in sorted(by_hour.items())],
        "markets_seen_24h": len({q["ticker"] for q in recent}),
        "movers_24h": movers[:25], "alerts": alerts[-50:][::-1], "closing_48h": near[:80],
    }
    try:
        import autotrade
        out["trading"] = autotrade.summary()
    except Exception as e:  # noqa: BLE001 - the page still shows the rest
        out["trading"] = {"error": str(e)}
    try:
        from evolution.ledger import Ledger
        led = Ledger()
        cycles = [c for c in led.read("cycles") if c.get("status") == "completed"]
        c = cycles[-1] if cycles else {}
        out["research"] = {"last_cycle": c.get("id"), "at": c.get("started_at"), "next_run": c.get("next_run"),
                           "learned": (c.get("learned") or [])[-6:], "weaknesses": c.get("weaknesses") or [],
                           "candidates": [{"id": k, "frozen_at": v.get("frozen_at")} for k, v in led.latest("models").items()
                                          if v.get("status") == "candidate"],
                           "mistakes_total": len(led.read("mistakes"))}
        freq = [e for e in led.read("experiments") if e.get("kind") == "observation frequency"]
        out["frequency_experiment"] = freq[-1]["result"] if freq else None
    except Exception as e:  # noqa: BLE001
        out["research"] = {"error": str(e)}
    return out


def export(out_dir: Path = OUT_DIR) -> Path:
    import export_site
    export_site.write("monitor", build(), out_dir)
    return out_dir / "monitor.json"


if __name__ == "__main__":
    print(export())
