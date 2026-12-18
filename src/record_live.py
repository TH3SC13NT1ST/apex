"""Step 7: record live Kalshi prices once a day, for paper trading (read-only, no account).

Each run saves every OPEN market in the series below, exactly as Kalshi returns it, plus
the Cleveland Fed's latest CPI nowcasts, all stamped with the time they were recorded.
Months from now these files let us score forecasts made on prices we really could have
traded at, with no hindsight: the point of the paper-trading phase.

Nothing here can place an order: it only calls public GET endpoints.
"""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
NOWCAST_URL = "https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting/nowcast_month.json"
SERIES = {
    "KXCPI": "CPI, month over month",
    "KXCPICORE": "core CPI, month over month",
    "KXPAYROLLS": "nonfarm payrolls",
    "KXU3": "unemployment rate",
    "KXFED": "fed funds rate after each meeting",
    "KXFEDDECISION": "size of each Fed move",
}
LIVE_DIR = Path("data/live")


def fetch_open_markets(series: str, get=requests.get, sleep=time.sleep) -> list[dict]:
    """Every open market in a series, following Kalshi's `cursor` across pages."""
    markets, cursor = [], None
    while True:
        params = {"series_ticker": series, "status": "open", "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        resp = get(f"{BASE_URL}/markets", params=params, timeout=30)
        resp.raise_for_status()
        body = resp.json()
        markets.extend(body.get("markets", []))
        cursor = body.get("cursor")
        if not cursor:
            return markets
        sleep(0.2)


def latest_nowcasts(charts: list[dict], min_month: str = "0000-00") -> dict:
    """{'2026-12': {'cpi': 0.05, 'core_cpi': 0.24, 'cpi_label': '12/16'}, ...} for months not yet released.

    min_month ('YYYY-MM') drops stale months that never got an official number, such as
    October 2025, which BLS skipped during the shutdown.
    """
    out = {}
    names = {"CPI Inflation": "cpi", "Core CPI Inflation": "core_cpi"}
    for c in charts:
        labels = [x["label"] for x in c["categories"][0]["category"]]
        entry = {}
        for s in c["dataset"]:
            key = names.get(s["seriesname"])
            if key is None:
                continue
            vals = [(lab, v["value"]) for lab, v in zip(labels, s["data"]) if v.get("value") not in ("", None)]
            if vals:
                entry[key] = float(vals[-1][1])
                entry[f"{key}_label"] = vals[-1][0]
        actual = next((s for s in c["dataset"] if s["seriesname"] == "Actual CPI Inflation"), None)
        released = actual and any(v.get("value") not in ("", None) for v in actual["data"])
        y, m = (int(x) for x in c["chart"]["subcaption"].split("-"))
        if entry and not released and f"{y:04d}-{m:02d}" >= min_month:
            out[c["chart"]["subcaption"]] = entry
    return out


def main() -> None:
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    day_dir = LIVE_DIR / now.strftime("%Y-%m-%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    counts, errors = {}, []
    for series in SERIES:
        try:
            markets = fetch_open_markets(series)
        except requests.RequestException as e:  # one series failing shouldn't lose the others
            print(f"  {series}: FAILED ({e})")
            errors.append(f"{series}: {e}")
            continue
        payload = {"source": f"{BASE_URL}/markets", "series_ticker": series, "recorded_at": now.isoformat(),
                   "count": len(markets), "markets": markets}
        (day_dir / f"{series}_{stamp}.json").write_text(json.dumps(payload), encoding="utf-8")
        counts[series] = len(markets)
    try:
        resp = requests.get(NOWCAST_URL, timeout=60, headers={"User-Agent": "apex-research/0.1"})
        resp.raise_for_status()
        y, m = (now.year, now.month - 2) if now.month > 2 else (now.year - 1, now.month + 10)
        nowcasts = latest_nowcasts(json.loads(resp.content.decode("utf-8-sig")), min_month=f"{y:04d}-{m:02d}")
        (day_dir / f"nowcast_{stamp}.json").write_text(
            json.dumps({"source": NOWCAST_URL, "recorded_at": now.isoformat(), "nowcasts": nowcasts}), encoding="utf-8")
        counts["nowcast months"] = len(nowcasts)
    except (requests.RequestException, ValueError, KeyError) as e:
        print(f"  nowcast: FAILED ({e})")
        errors.append(f"nowcast: {e}")
    write_manifest(day_dir, stamp, now, counts, errors)
    print(f"{now:%Y-%m-%d %H:%M} UTC recorded -> {day_dir}: {counts}")
    if errors and not counts:
        raise SystemExit(1)  # a total failure should fail the scheduled job, so it gets noticed


def write_manifest(day_dir: Path, stamp: str, now: datetime, counts: dict, errors: list[str]) -> Path:
    """One small file per run saying what worked, so the dashboard can show failures and gaps."""
    expected = len(SERIES) + 1  # every series plus the nowcast
    status = "ok" if not errors else ("failed" if not counts else "partial")
    if len(counts) < expected and not errors:
        status = "partial"
    path = day_dir / f"run_{stamp}.json"
    path.write_text(json.dumps({"run_id": stamp, "recorded_at": now.isoformat(),
                                "source": os.environ.get("APEX_SOURCE", "laptop"),
                                "status": status, "counts": counts, "errors": errors}), encoding="utf-8")
    return path


if __name__ == "__main__":
    main()
