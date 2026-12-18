"""Write the JSON files the dashboard reads (web/public/data/), from the database only.

If APEX_SITE_PASSPHRASE is set, every file is encrypted with AES-256-GCM under a key derived
from the passphrase (PBKDF2-SHA256, 600,000 rounds), so the site can be hosted on a public
static host while only someone with the passphrase can read the data. Without it, files are
written as plain JSON (for local use).
"""

import base64
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

import backtest
import ops
import paper
from fetch_etfs import CASH, UNIVERSE
from metrics import max_drawdown, sharpe
from record_live import SERIES
from store import rows

OUT_DIR = Path("web/public/data")
PBKDF2_ROUNDS = 600_000
DISCRETE_STEP = {"KXCPI": 0.1, "KXCPICORE": 0.1, "KXU3": 0.1}


# ---------- writing ----------

_KEYS: dict = {}


def site_salt() -> bytes:
    """A fixed, public salt for this site, so a device can remember its derived key across exports."""
    return os.environ.get("APEX_SITE_SALT", "apex-research-dashboard-v1").encode("utf-8")


def derive_key(passphrase: str, salt: bytes) -> bytes:
    if (passphrase, salt) not in _KEYS:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
        _KEYS[(passphrase, salt)] = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt,
                                               iterations=PBKDF2_ROUNDS).derive(passphrase.encode("utf-8"))
    return _KEYS[(passphrase, salt)]


def encrypt(payload: bytes, passphrase: str) -> dict:
    """AES-256-GCM with a fresh random IV per file; the key comes from the passphrase and site salt."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, iv = site_salt(), os.urandom(12)
    ct = AESGCM(derive_key(passphrase, salt)).encrypt(iv, payload, None)
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return {"encrypted": True, "v": 1, "kdf": "PBKDF2-SHA256", "rounds": PBKDF2_ROUNDS,
            "salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}


def clean(x):
    """JSON can't hold NaN or infinity; turn them into null."""
    if isinstance(x, float):
        return None if math.isnan(x) or math.isinf(x) else x
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    return x


def write(name: str, obj, out_dir: Path, plain: bool = False) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = json.dumps(clean(obj), default=str, separators=(",", ":")).encode("utf-8")
    passphrase = os.environ.get("APEX_SITE_PASSPHRASE")
    if passphrase and not plain:
        data = json.dumps(encrypt(data, passphrase)).encode("utf-8")
    (out_dir / f"{name}.json").write_bytes(data)


# ---------- markets ----------

def implied_distribution(ladder: list[dict], series: str) -> dict | None:
    """From 'above k' prices, the market's probability of each outcome range and its mean.

    Mid prices are forced to fall as the strike rises (a higher bar can't be likelier), which
    smooths out stale quotes. Approximate: it ignores the bid-ask spread and fees.
    """
    pts = sorted((r["strike"], r["mid"]) for r in ladder if r["mid"] is not None and r["strike"] is not None)
    if len(pts) < 2:
        return None
    probs, run = [], 1.0
    for k, p in pts:
        run = min(run, max(p, 0.0))
        probs.append((k, run))
    step = DISCRETE_STEP.get(series)
    gaps = [b[0] - a[0] for a, b in zip(probs, probs[1:])]
    typical = sorted(gaps)[len(gaps) // 2]
    buckets = []
    lo_k, lo_p = probs[0]
    buckets.append({"label": f"<= {lo_k:g}", "p": 1 - lo_p, "value": lo_k if step or series == "KXFED" else lo_k - typical / 2})
    for (k1, p1), (k2, p2) in zip(probs, probs[1:]):
        value = k2 if (step or series == "KXFED") else (k1 + k2) / 2
        buckets.append({"label": f"{k1:g} to {k2:g}", "p": p1 - p2, "value": value})
    hi_k, hi_p = probs[-1]
    buckets.append({"label": f"> {hi_k:g}", "p": hi_p, "value": hi_k + (step or typical / 2 if series != "KXFED" else 0.25)})
    total = sum(b["p"] for b in buckets)
    mean = sum(b["p"] * b["value"] for b in buckets) / total if total else None
    return {"buckets": buckets, "mean": mean}


def market_payload(con, series: str, now: datetime) -> dict:
    latest = paper.latest_snapshots(con)
    open_rows = [s for s in latest.values() if s["series"] == series and s["close_time"] > now.strftime("%Y-%m-%dT%H:%M:%SZ")]
    events = {}
    for s in open_rows:
        mid = (s["yes_bid"] + s["yes_ask"]) / 2 if s["yes_bid"] is not None and s["yes_ask"] else None
        events.setdefault(s["event_ticker"], []).append({
            "ticker": s["ticker"], "label": s["subtitle"], "strike": s["floor_strike"], "bid": s["yes_bid"],
            "ask": s["yes_ask"], "mid": mid, "last": s["last_price"], "volume": s["volume"],
            "open_interest": s["open_interest"], "close_time": s["close_time"], "recorded_at": s["recorded_at"],
            "title": s["title"]})
    out_events = []
    for ev, ladder in events.items():
        ladder.sort(key=lambda r: (r["strike"] is None, r["strike"]))
        dist = implied_distribution(ladder, series) if series != "KXFEDDECISION" else None
        # Implied mean on each recorded day, for the history chart.
        hist = rows(con, """SELECT s.recorded_at, m.floor_strike AS strike, (s.yes_bid + s.yes_ask) / 2.0 AS mid
                            FROM market_snapshots s JOIN markets m USING (ticker)
                            WHERE m.event_ticker = ? AND s.yes_ask > 0 ORDER BY s.recorded_at""", (ev,))
        by_time = {}
        for h in hist:
            by_time.setdefault(h["recorded_at"], []).append(h)
        mean_hist = []
        for t, lad in sorted(by_time.items()):
            d = implied_distribution(lad, series) if series != "KXFEDDECISION" else None
            if d and d["mean"] is not None:
                mean_hist.append([t, d["mean"]])
        # Every contract's recorded quotes (last 180 days), for the contract detail view.
        cutoff = (now - timedelta(days=180)).isoformat()
        ph = {}
        for h in rows(con, """SELECT s.ticker, s.recorded_at, s.yes_bid, s.yes_ask, s.volume FROM market_snapshots s
                              JOIN markets m USING (ticker) WHERE m.event_ticker = ? AND s.recorded_at >= ?
                              ORDER BY s.recorded_at""", (ev, cutoff)):
            ph.setdefault(h["ticker"], []).append([h["recorded_at"], h["yes_bid"], h["yes_ask"], h["volume"]])
        out_events.append({"event_ticker": ev, "close_time": min(r["close_time"] for r in ladder),
                           "ladder": ladder, "implied": dist, "implied_mean_history": mean_hist,
                           "price_history": ph})
    out_events.sort(key=lambda e: e["close_time"])
    # Released values for past events (one per event), from settled markets.
    released = rows(con, """SELECT event_ticker, MIN(close_time) AS close_time, MAX(settled_value) AS value
                            FROM markets WHERE series = ? AND settled_value IS NOT NULL GROUP BY event_ticker
                            ORDER BY close_time""", (series,))
    rel = []
    for r in released:
        try:
            rel.append([r["close_time"], float(str(r["value"]).rstrip("%").replace(",", ""))])
        except ValueError:
            continue
    # Per-ticker daily price history for the nearest event.
    price_hist = {}
    if out_events:
        for r in rows(con, """SELECT s.ticker, s.recorded_at, s.yes_bid, s.yes_ask FROM market_snapshots s
                              JOIN markets m USING (ticker) WHERE m.event_ticker = ? ORDER BY s.recorded_at""",
                      (out_events[0]["event_ticker"],)):
            mid = (r["yes_bid"] + r["yes_ask"]) / 2 if r["yes_ask"] else None
            price_hist.setdefault(r["ticker"], []).append([r["recorded_at"], mid])
    return {"series": series, "description": SERIES[series], "events": out_events, "released": rel,
            "nearest_price_history": price_hist}


def cpi_model(con, sigma: float) -> dict:
    """Nowcast-implied probabilities for the nearest CPI event (a retired model, shown for comparison)."""
    from baseline import prob_above
    latest = rows(con, "SELECT * FROM nowcasts ORDER BY recorded_at DESC")
    months = {}
    for r in latest:
        months.setdefault(r["target_month"], r)
    history = rows(con, "SELECT target_month, recorded_at, cpi, core_cpi FROM nowcasts ORDER BY recorded_at")
    return {"sigma": sigma, "latest": list(months.values()), "history": history,
            "prob_above": {m: {f"{k / 10:.1f}": prob_above(k / 10, r["cpi"], sigma) for k in range(-5, 11)}
                           for m, r in months.items() if r["cpi"] is not None}}


# ---------- paper trading ----------

def kalshi_equity(con, strategy: str) -> list[list]:
    trades = rows(con, "SELECT * FROM paper_trades WHERE strategy = ?", (strategy,))
    times = [r["recorded_at"] for r in rows(con, "SELECT DISTINCT recorded_at FROM market_snapshots ORDER BY 1")]
    if not times:
        return []
    out = []
    for t in times:
        snaps = None
        realized, unreal = 0.0, 0.0
        for tr in trades:
            if tr["decided_at"] > t:
                continue
            if tr["exit_at"] and tr["exit_at"] <= t:
                realized += paper.realized_pnl(tr)
            else:
                if snaps is None:
                    snaps = paper.latest_snapshots(con, t)
                s = snaps.get(tr["ticker"])
                mark = paper.mark_price(s, tr["side"]) if s else tr["entry_price"]
                unreal += tr["quantity"] * (mark - tr["entry_price"]) - tr["entry_fee"]
        out.append([t, paper.START_EQUITY + realized + unreal])
    # One point per day (the last), so curves from different strategies line up.
    daily = {}
    for t, v in out:
        daily[t[:10]] = [t, v]
    return list(daily.values())


def etf_equity(con, strategy: str, daily_px: pd.DataFrame) -> list[list]:
    trades = rows(con, "SELECT * FROM paper_trades WHERE strategy = ?", (strategy,))
    if not trades or daily_px.empty:
        return []
    start = pd.Timestamp(min(t["decided_at"][:10] for t in trades))
    out = []
    for d in daily_px.index[daily_px.index >= start]:
        ds = d.strftime("%Y-%m-%d")
        eq = paper.START_EQUITY
        for t in trades:
            if t["decided_at"][:10] > ds:
                continue
            if t["exit_at"] and t["exit_at"][:10] <= ds:
                eq += paper.realized_pnl(t)
            else:
                eq += paper.etf_value(t, daily_px, d) - t["quantity"] * t["entry_price"] - t["entry_fee"]
        out.append([ds + "T21:00:00+00:00", eq])
    return out


def curve_metrics(curve: list[list], trades: list[dict], now: datetime) -> dict:
    vals = [v for _, v in curve]
    m = {"equity": vals[-1] if vals else paper.START_EQUITY, "start_equity": paper.START_EQUITY,
         "observations": len(vals)}
    m["total_return"] = m["equity"] / paper.START_EQUITY - 1

    def change_since(days: int):
        if not curve:
            return 0.0
        cutoff = (now - timedelta(days=days)).isoformat()
        before = [v for t, v in curve if t <= cutoff]
        base = before[-1] if before else paper.START_EQUITY
        return vals[-1] - base

    m["pnl"] = {"day": change_since(1), "week": change_since(7), "month": change_since(30),
                "all": (vals[-1] if vals else paper.START_EQUITY) - paper.START_EQUITY}
    m["max_drawdown"] = max_drawdown([paper.START_EQUITY] + vals)
    rets = [b / a - 1 for a, b in zip(vals, vals[1:]) if a]
    m["sharpe"] = sharpe(rets, 252) if len(rets) >= 20 else None
    m["sharpe_note"] = None if m["sharpe"] is not None else f"needs 20+ daily returns (have {len(rets)})"
    closed = [t for t in trades if t["exit_at"]]
    m["closed_trades"] = len(closed)
    m["open_trades"] = len(trades) - len(closed)
    m["win_rate"] = (sum(paper.realized_pnl(t) > 0 for t in closed) / len(closed)) if closed else None
    m["realized_pnl"] = sum(paper.realized_pnl(t) for t in closed)
    return m


def paper_payload(con, now: datetime) -> dict:
    daily_px = paper.etf_prices(con)
    latest = paper.latest_snapshots(con)
    strategies = []
    for sid, info in paper.STRATEGIES.items():
        trades = rows(con, "SELECT * FROM paper_trades WHERE strategy = ? ORDER BY decided_at", (sid,))
        curve = kalshi_equity(con, sid) if info.kind == "kalshi" else etf_equity(con, sid, daily_px)
        enriched = []
        for t in trades:
            e = dict(t)
            if t["exit_at"]:
                e["realized_pnl"] = paper.realized_pnl(t)
            elif info.kind == "kalshi":
                s = latest.get(t["ticker"])
                e["mark"] = paper.mark_price(s, t["side"]) if s else None
                e["mark_time"] = s["recorded_at"] if s else None
                e["unrealized_pnl"] = (t["quantity"] * (e["mark"] - t["entry_price"]) - t["entry_fee"]
                                       if e["mark"] is not None else None)
            elif not daily_px.empty:
                v = paper.etf_value(t, daily_px, daily_px.index[-1])
                e["mark"] = v / t["quantity"]
                e["mark_time"] = daily_px.index[-1].strftime("%Y-%m-%d")
                e["unrealized_pnl"] = v - t["quantity"] * t["entry_price"] - t["entry_fee"]
            enriched.append(e)
        m = curve_metrics(curve, trades, now)
        open_cost = sum(t["quantity"] * t["entry_price"] + t["entry_fee"] for t in trades if not t["exit_at"])
        m["exposure"] = open_cost / m["equity"] if m["equity"] else None
        strategies.append({**info.__dict__, "metrics": m, "equity_curve": curve, "trades": enriched})
    return {"start_equity": paper.START_EQUITY, "strategies": strategies,
            "risk_limits": {"max_position_risk": 0.02, "max_event_risk": 0.10, "daily_loss_stop": 0.03,
                            "weekly_loss_stop": 0.06, "max_quote_age_minutes": 5}}


# ---------- research and backtest inputs ----------

def research_payload(con) -> dict:
    hist = rows(con, "SELECT experiment_id, run_at, code_version, result FROM experiments ORDER BY run_at")
    latest = {}
    runs = []
    for h in hist:
        r = json.loads(h["result"])
        latest[h["experiment_id"]] = {**r, "run_at": h["run_at"], "code_version": h["code_version"]}
        runs.append({"experiment_id": h["experiment_id"], "run_at": h["run_at"], "code_version": h["code_version"],
                     "verdict": r.get("verdict")})
    exps = sorted(latest.values(), key=lambda e: (e.get("trial_number") or 99, e["id"]))
    return {"experiments": exps, "runs": runs,
            "trial_count": sum(1 for e in exps if e.get("kind") in ("forecast", "trading rule", "backtest"))}


def backtest_inputs() -> dict:
    """Data for the in-browser backtester: month-end ETF prices and DEV-month Kalshi CPI rows."""
    monthly = backtest.load_monthly()
    etf = {"dates": [d.strftime("%Y-%m-%d") for d in monthly.index], "cash": CASH, "universe": list(UNIVERSE),
           "labels": UNIVERSE, "prices": {c: [float(v) for v in monthly[c]] for c in monthly.columns}}
    import baseline
    import nowcast_model
    base = baseline.build_rows()
    nc = {(r["ticker"], r["horizon_h"]): r["nowcast"] for r in nowcast_model.build_rows()}
    closes = {}
    import csv
    with baseline.SNAPSHOTS.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            closes[r["ticker"]] = r["close_time"]
    holdout = nowcast_model.HOLDOUT_START.isoformat()
    kalshi = [{"ticker": r["ticker"], "event": r["event_ticker"], "close": closes[r["ticker"]][:10],
               "h": r["horizon_h"], "bid": r["yes_bid"], "ask": r["yes_ask"], "mid": r["kalshi"],
               "last": round(r["last"], 4), "avg12": round(r["avg12"], 4),
               "nowcast": round(nc[(r["ticker"], r["horizon_h"])], 4) if (r["ticker"], r["horizon_h"]) in nc else None,
               "y": r["outcome"]}
              for r in base if closes[r["ticker"]] < holdout]
    return {"etf": etf, "kalshi": kalshi, "kalshi_holdout_start": holdout[:10]}


# ---------- system ----------

def system_payload(con, now: datetime) -> dict:
    from pipeline import CENTRAL, missed_days
    runs = rows(con, "SELECT * FROM collection_runs ORDER BY recorded_at DESC")
    for r in runs:
        r["counts"] = json.loads(r["counts"] or "{}")
        r["errors"] = json.loads(r["errors"] or "[]")
    last_ok = next((r for r in runs if r["status"] == "ok"), None)
    prun = rows(con, "SELECT * FROM pipeline_runs ORDER BY run_at DESC LIMIT 60")
    for r in prun:
        r["steps"] = json.loads(r["steps"])
    today = now.astimezone(CENTRAL).date()
    missed = [d for d in missed_days(con, today) if now.astimezone(CENTRAL).hour >= 9 or d != today.isoformat()]
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("markets", "market_snapshots", "nowcasts", "etf_prices", "paper_trades", "experiments")}
    last_etf = con.execute("SELECT MAX(date) FROM etf_prices").fetchone()[0]
    stale_hours = ((now - datetime.fromisoformat(last_ok["recorded_at"])).total_seconds() / 3600) if last_ok else None
    status = "ok"
    if stale_hours is None or stale_hours > 30 or missed:
        status = "degraded"
    if prun and prun[0]["status"] != "ok":
        status = "degraded"
    return {"status": status, "last_successful_collection": last_ok["recorded_at"] if last_ok else None,
            "hours_since_collection": stale_hours, "collection_runs": runs[:120], "pipeline_runs": prun,
            "missed_days": missed, "row_counts": counts, "last_etf_price_date": last_etf,
            "notifications": rows(con, "SELECT * FROM notifications ORDER BY id DESC LIMIT 100"),
            "schedule": ops.scheduler_status(now), "freshness": ops.freshness(con), "storage": ops.storage_status()}


def export(con, now: datetime | None = None, out_dir: Path = OUT_DIR) -> dict:
    now = now or datetime.now(timezone.utc)
    from pipeline import nowcast_sigma
    write("markets", {"generated_at": now.isoformat(),
                      "series": [market_payload(con, s, now) for s in SERIES],
                      "cpi_model": cpi_model(con, nowcast_sigma())}, out_dir)
    pp = paper_payload(con, now)
    write("paper", {"generated_at": now.isoformat(), **pp}, out_dir)
    write("research", {"generated_at": now.isoformat(), **research_payload(con)}, out_dir)
    write("backtest_inputs", {"generated_at": now.isoformat(), **backtest_inputs()}, out_dir)
    sysp = system_payload(con, now)
    write("system", {"generated_at": now.isoformat(), **sysp}, out_dir)
    write("manifest", {"generated_at": now.isoformat(), "encrypted": bool(os.environ.get("APEX_SITE_PASSPHRASE")),
                       "files": ["markets", "paper", "research", "backtest_inputs", "system"]}, out_dir, plain=True)
    return {"files": 6, "status": sysp["status"]}
