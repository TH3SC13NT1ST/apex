"""Does watching markets more often help? A controlled observation-frequency experiment.

Question (from Collin's continuous-monitoring request): does a forecaster that observes Kalshi prices
daily, hourly, every 5 minutes, every minute, or on every trade (event-driven) forecast final outcomes
better? More observations of the SAME contract are not more independent outcomes, so every comparison
is a paired test that resamples whole events (one release = one cluster), exactly like the rest of the
Evolution Engine.

Data: Kalshi's free public archive keeps one-minute candlesticks (bid/ask/trade OHLC) for minutes in
which something traded. For each settled DEVELOPMENT market (closing before the 2025-09-01 holdout;
holdout prices are never downloaded) we fetch the last 50 hours before the close at 1-minute resolution.

Design: one decision time per contract and horizon (T-1h and T-6h before the close). An observer with
sampling interval D only knows the book as of its latest scheduled look at or before the decision time
(looks on a fixed grid anchored at midnight UTC; the daily observer looks once a day at 12:00 UTC, near
APEX's real 7 AM Central check). The event-driven observer knows the last minute candle that ended by
the decision time. All observers predict with the market mid they saw (the champion model), so the
difference isolates the value of fresher information. A second arm adds features only higher-frequency
observers can compute (1-hour price change and range) to a logistic recalibration, fitted walk-forward.

    python src/evolve.py frequency fetch [--max N]   # resumable download of 1-minute candles
    python src/evolve.py frequency run               # the experiment; prints and records results
"""

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from evolution import guard, history, scoring

MINUTE_DIR = Path("data/raw/kalshi/candles_1m")
WINDOW = timedelta(hours=50)  # T-6h decision minus up to 24 h for the daily observer, plus margin
SERIES = ("KXCPI", "KXCPICORE", "KXPAYROLLS", "KXU3", "KXFED")
HORIZONS_H = (1, 6)
OBSERVERS = {  # name -> sampling interval in seconds (None = every trade / book change in the archive)
    "daily": 86400,
    "hourly": 3600,
    "5 minutes": 300,
    "1 minute": 60,
    "event-driven": None,
}
DAILY_ANCHOR_S = 12 * 3600  # the daily observer looks at 12:00 UTC (7 AM Central in winter)


def fetch(series_list=SERIES, max_requests: int = 5000, get=None, sleep=time.sleep) -> dict:
    """Download 1-minute candles for the last 50 h of each development market. Never overwrites."""
    if get is None:
        import requests
        get = requests.get
    MINUTE_DIR.mkdir(parents=True, exist_ok=True)
    done = {"fetched": 0, "skipped": 0, "errors": 0}
    for series in series_list:
        for m in history.dev_markets(series, history.SETTLED_DIR):
            path = MINUTE_DIR / f"{m['ticker']}.json"
            if path.exists():
                done["skipped"] += 1
                continue
            if done["fetched"] + done["errors"] >= max_requests:
                return {**done, "stopped": "request limit"}
            close = history._parse(m["close_time"])
            try:
                r = get(f"{history.BASE_URL}/historical/markets/{m['ticker']}/candlesticks",
                        params={"start_ts": int((close - WINDOW).timestamp()), "end_ts": int(close.timestamp()),
                                "period_interval": 1}, timeout=30)
                r.raise_for_status()
                body = r.json()
            except Exception:  # noqa: BLE001 - counted; the next run retries
                done["errors"] += 1
                sleep(1.0)
                continue
            path.write_text(json.dumps({"ticker": m["ticker"], "fetched_at": datetime.now(timezone.utc).isoformat(),
                                        "window_start": (close - WINDOW).isoformat(), "window_end": close.isoformat(),
                                        "candlesticks": body.get("candlesticks", [])}), encoding="utf-8")
            done["fetched"] += 1
            sleep(0.2)
    return done


def last_look(decision_ts: int, interval: int | None) -> int:
    """The latest moment at or before the decision time when this observer looked at the market."""
    if interval is None or interval < 60:
        return decision_ts
    if interval == 86400:
        t = (decision_ts - DAILY_ANCHOR_S) // 86400 * 86400 + DAILY_ANCHOR_S
        return t
    return decision_ts // interval * interval


def _mid(c: dict) -> float | None:
    try:
        bid, ask = float(c["yes_bid"]["close"]), float(c["yes_ask"]["close"])
    except (KeyError, TypeError, ValueError):
        return None
    if bid > 1 or ask > 1:
        bid, ask = bid / 100, ask / 100
    if ask <= 0 or ask < bid:
        return None
    return (bid + ask) / 2


def observation(candles: list[dict], seen_ts: int) -> tuple[float | None, int | None]:
    """Mid of the last candle that ENDED by seen_ts (what an observer looking then would know)."""
    best = None
    for c in candles:
        if c["end_period_ts"] <= seen_ts and _mid(c) is not None:
            if best is None or c["end_period_ts"] > best["end_period_ts"]:
                best = c
    return (_mid(best), best["end_period_ts"]) if best else (None, None)


def rows(series_list=SERIES, minute_dir: Path = MINUTE_DIR) -> list[dict]:
    """One row per (contract, horizon) where EVERY observer has a price, so all compare on the same rows."""
    out = []
    for series in series_list:
        for m in history.dev_markets(series, history.SETTLED_DIR):
            path = minute_dir / f"{m['ticker']}.json"
            if not path.exists():
                continue
            candles = json.loads(path.read_text(encoding="utf-8"))["candlesticks"]
            if not candles:
                continue
            close = history._parse(m["close_time"])
            for h in HORIZONS_H:
                dec = int((close - timedelta(hours=h)).timestamp())
                obs = {}
                for name, iv in OBSERVERS.items():
                    obs[name] = observation(candles, last_look(dec, iv))
                if any(v[0] is None for v in obs.values()):
                    continue
                hour_ago = observation(candles, dec - 3600)[0]
                window = [_mid(c) for c in candles if dec - 3600 < c["end_period_ts"] <= dec and _mid(c) is not None]
                out.append({
                    "series": series, "ticker": m["ticker"], "event_ticker": m["event_ticker"],
                    "close_time": close.isoformat(), "horizon_h": h,
                    "as_of": datetime.fromtimestamp(dec, timezone.utc).isoformat(),
                    "outcome": 1 if m["result"] == "yes" else 0,
                    "mid": {k: v[0] for k, v in obs.items()},
                    "age_s": {k: dec - v[1] for k, v in obs.items()},
                    "change_1h": (obs["event-driven"][0] - hour_ago) if hour_ago is not None else 0.0,
                    "range_1h": (max(window) - min(window)) if window else 0.0,
                    "trades_1h": len(window),
                })
    guard.assert_no_holdout(out)
    return out


def _logit(p):
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def _fit_predict(Xtr, ytr, Xte, l2=1.0):
    from evolution.models import fit_logistic, predict_logistic
    w, cov = fit_logistic(Xtr, ytr, prior_var=1.0 / l2)
    return predict_logistic(w, cov, Xte)[0]


def walk_forward_features(rs: list[dict], min_train_months: int = 12) -> np.ndarray:
    """Logistic recalibration of the event-driven mid plus 1-hour change and range, walk-forward by month."""
    months = sorted({r["close_time"][:7] for r in rs})
    pred = np.full(len(rs), np.nan)
    X = np.column_stack([_logit([r["mid"]["event-driven"] for r in rs]),
                         [r["change_1h"] for r in rs], [r["range_1h"] for r in rs],
                         [r["horizon_h"] == 1 for r in rs]]).astype(float)
    y = np.array([r["outcome"] for r in rs], float)
    close = [r["close_time"] for r in rs]
    asof = [r["as_of"] for r in rs]
    for mo in months[min_train_months:]:
        te = [i for i, r in enumerate(rs) if r["close_time"][:7] == mo]
        first = min(asof[i] for i in te)
        tr = [i for i in range(len(rs)) if close[i] < first]
        if len(tr) < 50:
            continue
        pred[te] = _fit_predict(X[tr], y[tr], X[te])
    return pred


def experiment(rs: list[dict], n_boot: int = 2000, seed: int = 0) -> dict:
    y = np.array([r["outcome"] for r in rs], float)
    clusters = [r["event_ticker"] for r in rs]
    res = {"contracts": len({r["ticker"] for r in rs}), "rows": len(rs), "events": len(set(clusters)),
           "series": sorted({r["series"] for r in rs}), "observers": {}, "comparisons": [], "by_horizon": {}}
    loss = {}
    for name in OBSERVERS:
        p = np.array([r["mid"][name] for r in rs])
        loss[name] = scoring.sq_loss(p, y)
        ages = np.array([r["age_s"][name] for r in rs])
        res["observers"][name] = {"brier": float(loss[name].mean()), "median_age_min": float(np.median(ages) / 60),
                                  "share_changed_vs_daily": float(np.mean(np.abs(p - np.array([r["mid"]["daily"] for r in rs])) > 1e-9))}
        res["by_horizon"][name] = {f"T-{h}h": float(loss[name][[r["horizon_h"] == h for r in rs]].mean())
                                   for h in HORIZONS_H}
    res["by_series"] = {}
    for sr in sorted({r["series"] for r in rs}):
        k = np.array([r["series"] == sr for r in rs])
        res["by_series"][sr] = {"rows": int(k.sum()), "events": len({c for c, kk in zip(clusters, k) if kk}),
                                "daily": float(loss["daily"][k].mean()), "event-driven": float(loss["event-driven"][k].mean())}
    tests = []
    for a, b in [("hourly", "daily"), ("5 minutes", "hourly"), ("1 minute", "5 minutes"), ("event-driven", "1 minute"),
                 ("event-driven", "daily")]:
        bt = scoring.paired_bootstrap(loss[a], loss[b], clusters, n_boot, seed)
        tests.append({"faster": a, "slower": b, "brier_diff": bt["diff"], "ci": bt["ci"], "p": bt["p_one_sided"]})
    # second arm: features only a high-frequency observer has
    pf = walk_forward_features(rs)
    ok = ~np.isnan(pf)
    if ok.sum() >= 50:
        lf = scoring.sq_loss(pf[ok], y[ok])
        bt = scoring.paired_bootstrap(lf, loss["event-driven"][ok], [c for c, k in zip(clusters, ok) if k], n_boot, seed)
        tests.append({"faster": "event-driven + 1h change/range (walk-forward)", "slower": "event-driven mid",
                      "brier_diff": bt["diff"], "ci": bt["ci"], "p": bt["p_one_sided"], "n": int(ok.sum())})
    # where it could matter most: contracts that traded in the hour before the decision
    act = np.array([r["trades_1h"] > 0 for r in rs])
    res["active_rows"] = int(act.sum())
    if act.sum() >= 50:
        ac = [c for c, k in zip(clusters, act) if k]
        bt = scoring.paired_bootstrap(loss["event-driven"][act], loss["daily"][act], ac, n_boot, seed)
        tests.append({"faster": "event-driven (traded in last hour only)", "slower": "daily", "brier_diff": bt["diff"],
                      "ci": bt["ci"], "p": bt["p_one_sided"], "n": int(act.sum()), "events": len(set(ac))})
    holm = scoring.holm([t["p"] for t in tests], 0.05)
    for t, sig in zip(tests, holm):
        t["holm_significant"] = bool(sig)
    res["comparisons"] = tests
    return res


def main(argv: list[str]) -> int:
    sub = argv[0] if argv else "run"
    if sub == "fetch":
        n = int(argv[argv.index("--max") + 1]) if "--max" in argv else 5000
        print(fetch(max_requests=n))
        return 0
    from evolution.ledger import Ledger
    rs = rows()
    if not rs:
        print("no 1-minute data yet: run `python src/evolve.py frequency fetch` first")
        return 1
    res = experiment(rs)
    led = Ledger()
    led.append("experiments", {"id": f"frequency:{datetime.now(timezone.utc):%Y%m%dT%H%MZ}", "status": "completed",
                               "kind": "observation frequency", "data": "dev 1-minute archive", "result": res})
    print(json.dumps(res, indent=1, default=float))
    return 0
