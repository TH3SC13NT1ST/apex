"""The permanent mistake database, and the test that keeps APEX from chasing noise.

A probabilistic forecaster is *supposed* to be wrong sometimes: a well-calibrated 20% call misses one
time in five. So every wrong-side prediction is recorded, but the question asked of a group of mistakes
is statistical: did contracts in this segment resolve YES more or less often than the model said, by
more than chance (Poisson-binomial z-test, Benjamini-Hochberg across segments)? If yes, it is a
learnable pattern and becomes an experiment idea. If no, it is ordinary uncertainty and the right
response is to do nothing, which beats retraining on noise.

Each record says: what was predicted, what happened, how confident the model was, what data it had,
which model version, whether conditions changed, whether data was bad or stale, the most likely cause
(software / data quality / model limitation / ordinary uncertainty / unforeseeable surprise), and what
could prevent it. Records are append-only; a re-classification is a new record, never an edit.
"""

from evolution import scoring
from evolution.ledger import Ledger

WRONG = 0.5        # probability given to what happened below this = wrong side
CONFIDENT = 0.3    # ... below this = a confident miss
SUSPECT_EVENTS = {"KXCPI-25OCT"}  # settled although BLS published no October 2025 CPI (docs/research_log.md)


def data_flags(r: dict) -> list[str]:
    flags = []
    if r.get("yes_bid") is not None and r["yes_bid"] <= 0 and r.get("yes_ask", 1) >= 0.99:
        flags.append("empty order book")
    if r.get("spread") is not None and r["spread"] > 0.10:
        flags.append(f"wide spread ({r['spread'] * 100:.0f}c)")
    if r.get("event_ticker") in SUSPECT_EVENTS:
        flags.append("suspect settlement (no official release)")
    if r.get("p") is not None and not 0 <= r["p"] <= 1:
        flags.append("invalid probability")
    return flags


def classify(r: dict, others: dict[str, float | None], move: float | None) -> tuple[str, str]:
    """Initial cause and prevention for one miss. Segment tests later may upgrade 'ordinary uncertainty'
    to 'model limitation'."""
    flags = data_flags(r)
    if "invalid probability" in flags:
        return "software", "Add a validation check that rejects predictions outside [0, 1] before scoring."
    if any(f.startswith(("empty", "suspect")) for f in flags):
        return "data quality", "Exclude or down-weight quotes with no real order book and settlements without an official source."
    given = {k: (v if r["outcome"] == 1 else 1 - v) for k, v in others.items() if v is not None}
    if given and all(v < CONFIDENT for v in given.values()):
        return ("unforeseeable surprise",
                "Every model and the market agreed and were wrong: a genuine surprise. No change; keep sizing small.")
    if move is not None and abs(move) > 0.15:
        return ("conditions changed",
                "The price moved a lot between snapshots; prefer the latest quote and test a staleness feature.")
    return "ordinary uncertainty", "None needed unless this segment proves miscalibrated."


def extract(led: Ledger, preds: list[dict], model_id: str, spec: str, source: str,
            all_preds: dict[str, list[dict]] | None = None, problem: str = "kalshi_cpi_brackets") -> int:
    """Record every wrong-side prediction once. Returns how many new records were written."""
    others_by_key = {}
    for mid, pr in (all_preds or {}).items():
        if mid == model_id:
            continue
        for x in pr:
            others_by_key.setdefault((x["ticker"], x["as_of"]), {})[mid] = x["p"]
    by_ticker = {}
    for x in preds:
        by_ticker.setdefault(x["ticker"], []).append(x)
    n = 0
    for r in preds:
        if r["p"] is None:
            continue
        given = r["p"] if r["outcome"] == 1 else 1 - r["p"]
        if given >= WRONG:
            continue
        same = sorted(by_ticker[r["ticker"]], key=lambda x: x["as_of"])
        earlier = [x for x in same if x["as_of"] < r["as_of"]]
        move = r["mid"] - earlier[-1]["mid"] if earlier and r.get("mid") is not None else None
        others = others_by_key.get((r["ticker"], r["as_of"]), {})
        cause, fix = classify(r, others, move)
        rec = {"id": f"{source}:{model_id}:{r['ticker']}:{r['as_of']}", "source": source, "model_id": model_id,
               "problem": problem,
               "model_spec": spec, "ticker": r["ticker"], "event_ticker": r["event_ticker"], "as_of": r["as_of"],
               "horizon_h": r["horizon_h"], "predicted_yes": r["p"], "outcome": r["outcome"],
               "prob_given_to_outcome": given, "confidence": max(r["p"], 1 - r["p"]),
               "severity": "confident miss" if given < CONFIDENT else "miss",
               "features": {"mid": r.get("mid"), "spread": r.get("spread"), "train_rows": r.get("train_rows"),
                            "other_models": others},
               "conditions_changed": move is not None and abs(move) > 0.15, "price_move_since_last": move,
               "data_flags": data_flags(r), "cause": cause, "prevention": fix}
        if led.append_once("mistakes", rec, "id"):
            n += 1
    return n


def paper_losses(led: Ledger, trades: list[dict]) -> int:
    """Closed simulated trades that lost money become mistake records too."""
    n = 0
    for t in trades:
        if not t.get("exit_at"):
            continue
        pnl = t["quantity"] * (t["exit_price"] - t["entry_price"]) - t["entry_fee"] - (t["exit_fee"] or 0)
        if pnl >= 0:
            continue
        rec = {"id": f"paper:{t['strategy']}:{t['ticker']}:{t['decided_at']}", "source": "paper trading",
               "model_id": t["strategy"], "ticker": t["ticker"], "event_ticker": t.get("event_ticker"),
               "as_of": t["decided_at"], "predicted_yes": t.get("est_prob"), "outcome": t.get("exit_reason"),
               "confidence": t.get("est_prob"), "severity": "losing trade", "pnl": pnl,
               "features": {"reasoning": t["reasoning"], "entry_price": t["entry_price"], "side": t["side"]},
               "conditions_changed": None, "data_flags": [], "cause": "to review",
               "prevention": "Check whether the loss is within the strategy's stated probability (see segment tests)."}
        if led.append_once("mistakes", rec, "id"):
            n += 1
    return n


def segments(preds: list[dict]) -> dict[str, list[dict]]:
    seg = {}
    for r in preds:
        if r["p"] is None:
            continue
        b = min(int(r["p"] * 10), 9)
        seg.setdefault(f"stated {b * 10}-{b * 10 + 10}%", []).append(r)
        seg.setdefault(f"horizon T-{r['horizon_h']}h", []).append(r)
        sp = r.get("spread") or 0
        seg.setdefault("spread > 5c" if sp > 0.05 else "spread <= 5c", []).append(r)
    return seg


def pattern_test(preds: list[dict], min_n: int = 20, q: float = 0.10) -> list[dict]:
    """For each segment: stated vs realized YES frequency, z, p-value, and BH-adjusted verdict."""
    tests = []
    for name, rs in segments(preds).items():
        if len(rs) < min_n:
            continue
        p = [r["p"] for r in rs]
        y = [r["outcome"] for r in rs]
        z, pv = scoring.poisson_binomial_z(p, y)
        wrong = sum(1 for r in rs if (r["p"] if r["outcome"] == 1 else 1 - r["p"]) < WRONG)
        tests.append({"segment": name, "n": len(rs), "stated_yes": sum(p) / len(p), "realized_yes": sum(y) / len(y),
                      "z": z, "p_value": pv, "misses": wrong})
    flags = scoring.benjamini_hochberg([t["p_value"] for t in tests], q) if tests else []
    for t, f in zip(tests, flags):
        if f:
            t["verdict"] = "learnable pattern: " + ("model overconfident in YES" if t["z"] < 0 else "model underconfident in YES")
        else:
            t["verdict"] = "consistent with ordinary uncertainty"
    tests.sort(key=lambda t: t["p_value"])
    return tests


def summary(led: Ledger) -> dict:
    ms = list(led.latest("mistakes").values())
    by_cause, by_source, by_problem = {}, {}, {}
    for m in ms:
        pr = m.get("problem", "kalshi_cpi_brackets" if m.get("source") != "paper trading" else "paper trading")
        by_problem[pr] = by_problem.get(pr, 0) + 1
        by_cause[m["cause"]] = by_cause.get(m["cause"], 0) + 1
        by_source[m["source"]] = by_source.get(m["source"], 0) + 1
    worst = sorted([m for m in ms if m.get("prob_given_to_outcome") is not None],
                   key=lambda m: m["prob_given_to_outcome"])[:15]
    return {"total": len(ms), "by_cause": by_cause, "by_source": by_source, "by_problem": by_problem, "worst": worst,
            "confident_misses": sum(1 for m in ms if m.get("severity") == "confident miss")}
