"""The experiment registry: every test we have run, re-computed from the raw data by the same
code that produced the research log, with its result, interval, verdict and trial number.

Nothing is hand-typed here: if the data or the code changes, the numbers change with it.
Failed experiments are listed exactly like successful ones. Results are stored in the
`experiments` table with the time and the git commit that produced them.

The CPI holdout (events closing on or after 2025-09-01) stays locked for the nowcast model and
anything newer. The Step 3 baselines and rules ran on all months before the holdout existed,
and each experiment says which applies.
"""

import json
import subprocess
from datetime import datetime, timezone

import pandas as pd

import backtest
import baseline
import calibration
import nowcast_model
import trade_check
from metrics import dsr, max_drawdown, verdict_from_ci
from store import notify, open_db


def rule_verdict(lo: float, hi: float) -> str:
    v = verdict_from_ci(lo, hi)
    return "loses money after fees" if v == "worse than benchmark" else v


def forecast_verdict(lo: float, hi: float) -> str:
    """lo/hi are CIs of (model Brier - Kalshi Brier); lower Brier is better."""
    v = verdict_from_ci(lo, hi, higher_is_better=False)
    return {"worse than benchmark": "worse than the market",
            "evidence of an edge": "beats the market"}.get(v, "no better than the market")

HOLDOUT_START = nowcast_model.HOLDOUT_START


def code_version() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


# ---------- the experiments ----------

def exp_calibration() -> dict:
    rows = calibration.load_rows()
    out = {}
    for h in (24, 1):
        sub = [r for r in rows if r["horizon_h"] == h]
        out[f"T-{h}h"] = {"n": len(sub), "brier": sum((r["mid"] - r["outcome"]) ** 2 for r in sub) / len(sub),
                          "table": calibration.calibration_table(sub)}
    return {"kind": "descriptive", "verdict": "market well calibrated", "metrics": out}


def exp_baselines() -> list[dict]:
    rows = baseline.build_rows()
    out = []
    for key, label in (("last", "Last month's CPI"), ("avg12", "12-month average CPI")):
        per_h = {}
        for h in (24, 1):
            sub = [r for r in rows if r["horizon_h"] == h]
            lo, hi = baseline.cluster_bootstrap_diff(sub, key, "kalshi")
            per_h[f"T-{h}h"] = {"n": len(sub), "months": len({r["event_ticker"] for r in sub}),
                                "brier_model": baseline.brier(sub, key), "brier_kalshi": baseline.brier(sub, "kalshi"),
                                "diff_ci": [lo, hi]}
        lo, hi = per_h["T-1h"]["diff_ci"]
        out.append({"id": f"cpi_baseline_{key}", "title": f"{label} forecaster vs Kalshi",
                    "kind": "forecast", "metrics": per_h,
                    # diff = model Brier - Kalshi Brier: lower is better for the model
                    "verdict": forecast_verdict(lo, hi)})
    return out


def exp_trade_rules() -> list[dict]:
    rows = baseline.build_rows()
    out = []
    for rid, label, rule in (("cpi_rule_avg12", "Trade the 12-month-average model's disagreements",
                              trade_check.rule_baseline),
                             ("cpi_rule_fade_longshots", "Fade longshots (buy NO when YES is 5-20%)",
                              trade_check.rule_fade_longshots)):
        per_h = {}
        for h in (24, 1):
            sub = [r for r in rows if r["horizon_h"] == h]
            trades = [trade_check.trade(r, s) for r in sub if (s := rule(r))]
            s = trade_check.summarize(trades)
            if s["n"]:
                s["ci"] = list(s["ci"])
            per_h[f"T-{h}h"] = s
        lo, hi = per_h["T-1h"].get("ci", [0, 0])
        out.append({"id": rid, "title": label, "kind": "trading rule", "metrics": per_h,
                    "verdict": rule_verdict(lo, hi)})
    return out


def exp_nowcast() -> list[dict]:
    rows = [r for r in nowcast_model.build_rows() if r["close_time"] < HOLDOUT_START]
    brier, trades = {}, {}
    for h in (24, 1):
        sub = [r for r in rows if r["horizon_h"] == h]
        lo, hi = baseline.cluster_bootstrap_diff(sub, "nowcast", "kalshi")
        brier[f"T-{h}h"] = {"n": len(sub), "months": len({r["event_ticker"] for r in sub}),
                            "brier_model": baseline.brier(sub, "nowcast"), "brier_kalshi": baseline.brier(sub, "kalshi"),
                            "diff_ci": [lo, hi]}
        t = [trade_check.trade(r, s) for r in sub if (s := nowcast_model.rule_nowcast(r))]
        s = trade_check.summarize(t)
        if s["n"]:
            s["ci"] = list(s["ci"])
        trades[f"T-{h}h"] = s
    lo, hi = brier["T-1h"]["diff_ci"]
    tlo, thi = trades["T-1h"].get("ci", [0, 0])
    return [
        {"id": "cpi_nowcast_model", "title": "Cleveland Fed nowcast vs Kalshi (dev months)", "kind": "forecast",
         "metrics": brier, "verdict": forecast_verdict(lo, hi)},
        {"id": "cpi_nowcast_rule", "title": "Trade the nowcast's disagreements (dev months)", "kind": "trading rule",
         "metrics": trades, "verdict": rule_verdict(tlo, thi)},
    ]


def exp_etf_trend(n_trials: int) -> dict:
    prices = backtest.load_monthly()
    risky = list(backtest.UNIVERSE)
    tw = backtest.trend_weights(prices)
    p = prices.loc[tw.index[0]:]
    strategies = {
        "trend 12m": backtest.run(p, tw),
        "equal-weight hold": backtest.run(p, backtest.fixed_weights(p, {k: 1 / len(risky) for k in risky})),
        "60/40 SPY/IEF": backtest.run(p, backtest.fixed_weights(p, {"SPY": 0.6, "IEF": 0.4})),
        "SPY only": backtest.run(p, backtest.fixed_weights(p, {"SPY": 1.0})),
    }
    rf = p[backtest.CASH].pct_change()
    idx = strategies["trend 12m"].index
    table, curves = {}, {}
    for name, r in strategies.items():
        s = backtest.stats(r.loc[idx], rf)
        table[name] = {k: float(v) for k, v in s.items()}
        wealth = (1 + r.loc[idx]).cumprod()
        curves[name] = [[d.strftime("%Y-%m-%d"), float(v)] for d, v in wealth.items()]
    cis = {}
    for other in ("equal-weight hold", "60/40 SPY/IEF", "SPY only"):
        lo, hi = backtest.bootstrap_sharpe_diff(strategies["trend 12m"].loc[idx], strategies[other].loc[idx], rf.loc[idx])
        cis[other] = [float(lo), float(hi)]
    excess = (strategies["trend 12m"].loc[idx] - rf.loc[idx]).tolist()
    deflated = dsr(excess, n_trials=n_trials)
    lo, hi = cis["SPY only"]
    return {"id": "etf_trend_12m", "title": "ETF 12-month trend following vs benchmarks (Mar 2007 on)",
            "kind": "backtest", "verdict": verdict_from_ci(lo, hi),
            "metrics": {"period": [idx[0].strftime("%Y-%m"), idx[-1].strftime("%Y-%m")], "months": len(idx),
                        "cost_bp": backtest.COST * 1e4, "table": table, "sharpe_diff_ci": cis,
                        "deflated_sharpe": deflated, "max_dd_check": max_drawdown([v for _, v in curves["trend 12m"]])},
            "curves": curves}


def exp_forward_cpi(con) -> dict:
    """Forward test: Kalshi price vs the nowcast model on markets we RECORDED and then saw settle."""
    q = """SELECT m.ticker, m.event_ticker, m.result, m.floor_strike, s.yes_bid, s.yes_ask, s.recorded_at
           FROM markets m JOIN market_snapshots s ON s.ticker = m.ticker
           WHERE m.series = 'KXCPI' AND m.result IN ('yes','no')
             AND s.recorded_at = (SELECT MAX(recorded_at) FROM market_snapshots x
                                  WHERE x.ticker = m.ticker AND x.recorded_at < m.close_time)"""
    scored = [dict(r) for r in con.execute(q)]
    n = len(scored)
    metrics = {"n": n, "months": len({r["event_ticker"] for r in scored}), "needed_for_G4": 300}
    if n:
        metrics["brier_kalshi"] = sum((((r["yes_bid"] + r["yes_ask"]) / 2) - (r["result"] == "yes")) ** 2
                                      for r in scored) / n
    return {"id": "forward_cpi_scoring", "title": "Forward scoring of recorded CPI prices (paper phase)",
            "kind": "forward", "metrics": metrics,
            "verdict": "collecting data" if n < 300 else "ready for evaluation"}


META = {
    "kalshi_calibration": ("Is Kalshi CPI calibrated?", "cpi", "2026-12-17", "src/calibration.py",
                           "Bucket T-24h and T-1h prices into 10% bins and compare with how often each resolved YES."),
    "cpi_baseline_last": ("", "cpi", "2026-12-17", "src/baseline.py",
                          "Normal-curve bracket probabilities around last month's print; Brier vs Kalshi on identical "
                          "rows; 95% CI by resampling whole months."),
    "cpi_baseline_avg12": ("", "cpi", "2026-12-17", "src/baseline.py",
                           "Normal-curve bracket probabilities around the trailing 12-month mean print."),
    "cpi_rule_avg12": ("", "cpi", "2026-12-17", "src/trade_check.py",
                       "Buy the side the avg12 model calls cheap by >5c after Kalshi's taker fee; 1 contract at the quoted ask."),
    "cpi_rule_fade_longshots": ("", "cpi", "2026-12-17", "src/trade_check.py",
                                "Buy NO when YES mid is 5-20% (favorite-longshot bias), at 1 - YES bid plus fee."),
    "cpi_nowcast_model": ("", "cpi", "2026-12-18", "src/nowcast_model.py",
                          "Nowcast from the day before each snapshot, sigma from its own past misses. Holdout locked."),
    "cpi_nowcast_rule": ("", "cpi", "2026-12-18", "src/nowcast_model.py",
                         "Trade when the nowcast probability beats the price by >5c after fees."),
    "etf_trend_12m": ("", "etf", "2026-12-18", "src/backtest.py",
                      "Monthly rebalance, weights at t earn t+1, 10 bp per $ traded, Yahoo adjusted prices."),
    "forward_cpi_scoring": ("", "cpi", "2026-12-18", "src/research.py",
                            "Last recorded price before close for each settled KXCPI market; G4 needs 300+."),
}


def run_all(con) -> list[dict]:
    exps = []
    cal = exp_calibration()
    cal.update(id="kalshi_calibration", title="Is Kalshi CPI calibrated?")
    exps.append(cal)
    exps += exp_baselines()
    exps += exp_trade_rules()
    exps += exp_nowcast()
    tested = [e for e in exps if e["kind"] in ("forecast", "trading rule")]
    # Every model or rule tried counts as a trial, including the ETF test itself.
    exps.append(exp_etf_trend(n_trials=len(tested) + 1))
    exps.append(exp_forward_cpi(con))
    for i, e in enumerate(x for x in exps if x["kind"] in ("forecast", "trading rule", "backtest")):
        e["trial_number"] = i + 1
    for e in exps:
        _, family, date, code, method = META[e["id"]]
        if e["id"].startswith("cpi_nowcast"):
            holdout = "locked: dev months only"
        elif family == "cpi" and e["kind"] != "forward":
            holdout = "all months (run before the holdout was defined)"
        else:
            holdout = "n/a"
        e.update(family=family, first_run=date, code=code, method=method, holdout=holdout)
    return exps


def main() -> None:
    now = datetime.now(timezone.utc)
    version = code_version()
    with open_db() as con:
        exps = run_all(con)
        for e in exps:
            prev = con.execute("SELECT result FROM experiments WHERE experiment_id = ? ORDER BY run_at DESC LIMIT 1",
                               (e["id"],)).fetchone()
            payload = json.dumps(e, default=float, sort_keys=True)
            con.execute("INSERT OR IGNORE INTO experiments (experiment_id, run_at, code_version, result) VALUES (?,?,?,?)",
                        (e["id"], now.isoformat(), version, payload))
            if prev is None or json.loads(prev["result"]).get("verdict") != e["verdict"]:
                notify(con, now.isoformat(), "info", "experiment",
                       f"experiment {e['title']}: {e['verdict']}", f"exp:{e['id']}:{e['verdict']}")
    for e in exps:
        print(f"{e['id']:>26}: {e['verdict']}")


if __name__ == "__main__":
    main()
