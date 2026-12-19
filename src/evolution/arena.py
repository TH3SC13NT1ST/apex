"""Champion versus challenger.

The champion is APEX's approved reference forecaster for a problem. It starts as the market's own
price (market_mid_v1) because nothing has beaten it yet. A challenger goes through three gates:

1. Development (walk-forward on dev months). Pre-registered before it runs. It must beat the champion
   on Brier score by more than chance after a Holm correction for every challenger tested in the same
   cycle, without a meaningful loss on log loss, calibration (ECE) or simulated trading after fees.
   Dev data is fixed, so each challenger is tested there once per champion; repeating the test can't
   produce new evidence, it can only produce false discoveries.
2. Forward confirmation. A challenger that passes is frozen (fitted on all dev rows, at a recorded time)
   and scored only on live-recorded markets that settle AFTER it was frozen. It needs at least
   FORWARD_MIN_EVENTS releases and FORWARD_MIN_ROWS contracts, and must beat the champion there too.
3. Human approval. A challenger that passes both gates becomes a pending approval. Nothing is promoted
   automatically. `python src/evolve.py approve <request>` promotes it; `rollback` restores any earlier
   champion. Every change is in the approvals ledger.

The champion here does not trade. Paper strategies are frozen and versioned in src/paper.py; a new
champion is evidence for designing a new paper strategy version, which is a separate, reviewed change.
"""

import hashlib
import json
import time

import numpy as np

from evolution import guard, scoring
from evolution.ledger import Ledger, now_iso
from evolution.models import CHAMPION_DEFAULT, ZOO, fit_frozen, walk_forward

PROBLEM = "kalshi_cpi_brackets"
ALPHA = 0.05
FORWARD_MIN_EVENTS = 4
FORWARD_MIN_ROWS = 60
TOLERANCE = {"log_loss": 0.005, "ece": 0.02, "pnl_per_contract": 0.01}
TRADE_MARGIN = 0.03


def taker_fee(price: float) -> float:
    import math
    return math.ceil(round(0.07 * price * (1 - price) * 100, 6)) / 100


def spec_hash(model_id: str) -> str:
    m = ZOO[model_id]
    return hashlib.sha256(json.dumps([m.id, m.description, m.complexity]).encode()).hexdigest()[:12]


# ---------- the champion ----------

def champion_history(led: Ledger, problem: str = PROBLEM) -> list[dict]:
    return [r for r in led.read("approvals") if r.get("type") == "champion_change" and r.get("problem") == problem]


def current_champion(led: Ledger, problem: str = PROBLEM) -> str:
    h = champion_history(led, problem)
    return h[-1]["model_id"] if h else CHAMPION_DEFAULT


# ---------- decisions: trading on the model, with abstention ----------

def decisions(preds: list[dict], margin: float = TRADE_MARGIN, max_unc: float | None = None) -> dict:
    """Simulated one-contract trades: buy the side the model calls cheap by more than fee + margin.
    Rows the model can't price, or is too unsure about, are skipped (abstention). Reports coverage
    with accuracy so abstaining can't masquerade as skill."""
    trades = []
    for r in preds:
        if r["p"] is None or r.get("yes_bid") is None:
            continue
        if max_unc is not None and r["unc"] is not None and r["unc"] > max_unc:
            continue
        best = None
        for side, prob, cost in (("yes", r["p"], r["yes_ask"]), ("no", 1 - r["p"], 1 - r["yes_bid"])):
            if 0 < cost < 1:
                edge = prob - cost - taker_fee(cost)
                if edge > margin and (best is None or edge > best[1]):
                    best = (side, edge, cost)
        if best:
            side, edge, cost = best
            win = r["outcome"] if side == "yes" else 1 - r["outcome"]
            trades.append({"event_ticker": r["event_ticker"], "as_of": r["as_of"],
                           "pnl": win - cost - taker_fee(cost), "win": win})
    n_rows = sum(1 for r in preds if r["p"] is not None)
    out = {"trades": len(trades), "coverage": len(trades) / n_rows if n_rows else 0.0}
    if trades:
        trades.sort(key=lambda t: t["as_of"])
        pnl = np.array([t["pnl"] for t in trades])
        equity = np.cumsum(pnl)
        peak = np.maximum.accumulate(np.concatenate([[0.0], equity]))[1:]
        out.update(pnl_per_contract=float(pnl.mean()), win_rate=float(np.mean([t["win"] for t in trades])),
                   total_pnl=float(pnl.sum()), max_drawdown=float((equity - peak).min()))
        if len(set(t["event_ticker"] for t in trades)) >= 3:
            b = scoring.paired_bootstrap(pnl, np.zeros(len(pnl)), [t["event_ticker"] for t in trades], 1000)
            out["pnl_ci"] = b["ci"]
    return out


# ---------- scoring a set of predictions ----------

def score(preds: list[dict]) -> dict:
    ok = [r for r in preds if r["p"] is not None]
    if not ok:
        return {"n": 0}
    p = [r["p"] for r in ok]
    y = [r["outcome"] for r in ok]
    out = scoring.summary(p, y, [r["event_ticker"] for r in ok])
    unc = [r["unc"] for r in ok]
    if all(u is not None for u in unc):
        out["selective_by_uncertainty"] = scoring.selective(p, y, unc)
    return out


def by_month(preds: list[dict]) -> list[dict]:
    months = {}
    for r in preds:
        if r["p"] is not None:
            months.setdefault(r["month"], []).append(r)
    return [{"month": m, "n": len(v), "brier": scoring.brier([r["p"] for r in v], [r["outcome"] for r in v])}
            for m, v in sorted(months.items())]


def compare(chal: list[dict], champ: list[dict], n_boot: int) -> dict:
    """Paired comparison on the rows both models priced."""
    cm = {(r["ticker"], r["as_of"]): r for r in champ if r["p"] is not None}
    pairs = [(r, cm[(r["ticker"], r["as_of"])]) for r in chal if r["p"] is not None and (r["ticker"], r["as_of"]) in cm]
    if len(pairs) < 10:
        return {"n": len(pairs), "insufficient": True}
    a = [x for x, _ in pairs]
    b = [x for _, x in pairs]
    y = [x["outcome"] for x in a]
    ev = [x["event_ticker"] for x in a]
    pa, pb = [x["p"] for x in a], [x["p"] for x in b]
    brier = scoring.paired_bootstrap(scoring.sq_loss(pa, y), scoring.sq_loss(pb, y), ev, n_boot)
    ll = scoring.paired_bootstrap(scoring.log_losses(pa, y), scoring.log_losses(pb, y), ev, n_boot, seed=1)
    da, db = decisions(a), decisions(b)
    return {"n": len(pairs), "events": brier["clusters"], "brier": brier, "log_loss": ll,
            "ece": {"challenger": scoring.ece(pa, y), "champion": scoring.ece(pb, y)},
            "decisions": {"challenger": da, "champion": db}}


def deteriorations(c: dict) -> list[str]:
    bad = []
    if c["log_loss"]["ci"][0] > TOLERANCE["log_loss"]:
        bad.append(f"log loss worse (95% CI {c['log_loss']['ci'][0]:+.4f} to {c['log_loss']['ci'][1]:+.4f})")
    if c["ece"]["challenger"] - c["ece"]["champion"] > TOLERANCE["ece"]:
        bad.append(f"calibration error up {c['ece']['challenger'] - c['ece']['champion']:+.3f}")
    dc, dp = c["decisions"]["challenger"], c["decisions"]["champion"]
    if dc.get("trades", 0) >= 20 and dc.get("pnl_per_contract", 0) < min(dp.get("pnl_per_contract", 0), 0) - TOLERANCE["pnl_per_contract"]:
        bad.append(f"simulated trades lose {dc['pnl_per_contract'] * 100:.1f} c/contract after fees")
    return bad


# ---------- development gate ----------

def leaderboard(rows: list[dict], model_ids: list[str], budget: guard.Budget | None = None) -> dict:
    """Walk-forward predictions and scores for each model (descriptive; no test is run here)."""
    preds, table = {}, []
    for mid in model_ids:
        if budget:
            budget.check(f"walk-forward {mid}")
        t0 = time.perf_counter()
        pr = walk_forward(ZOO[mid], rows)
        secs = time.perf_counter() - t0
        lookup = {(r["ticker"], r["as_of"]): r for r in rows}
        for p in pr:
            src = lookup[(p["ticker"], p["as_of"])]
            p["yes_bid"], p["yes_ask"] = src["yes_bid"], src["yes_ask"]
        preds[mid] = pr
        s = score(pr)
        horizons = {}
        for h in (1, 24):
            sub = [r for r in pr if r["horizon_h"] == h and r["p"] is not None]
            if sub:
                horizons[f"T-{h}h"] = scoring.brier([r["p"] for r in sub], [r["outcome"] for r in sub])
        m = ZOO[mid]
        table.append({"model_id": mid, "name": m.name, "family": m.family, "complexity": m.complexity,
                      "seconds": secs, "by_horizon": horizons, "monthly": by_month(pr), "decisions": decisions(pr),
                      **{k: s.get(k) for k in ("n", "events", "brier", "log_loss", "accuracy", "ece", "reliability",
                                               "resolution", "selective", "selective_by_uncertainty",
                                               "reliability_table")}})
    table.sort(key=lambda r: (r["brier"] is None, r["brier"]))
    return {"preds": preds, "table": table}


def dev_gate(led: Ledger, cycle_id: str, rows: list[dict], challengers: list[str], champion: str,
             board: dict, data_fp: str, hypotheses: dict[str, str], n_boot: int, problem: str = PROBLEM) -> list[dict]:
    """Pre-register, test and record each challenger against the champion. Returns the results."""
    results = []
    for mid in challengers:
        exp_id = f"{cycle_id}:{mid}" if problem == PROBLEM else f"{cycle_id}:{problem}:{mid}"
        led.append("experiments", {
            "id": exp_id, "status": "registered", "cycle": cycle_id, "problem": problem, "model_id": mid,
            "spec_hash": spec_hash(mid), "champion": champion, "data": "dev walk-forward", "data_fingerprint": data_fp,
            "hypothesis": hypotheses.get(mid, f"{ZOO[mid].name} has a lower Brier score than {champion}"),
            "primary_metric": "Brier score (paired, events resampled)",
            "success_rule": f"Holm-adjusted one-sided p < {ALPHA} across this cycle's challengers, and no "
                            f"deterioration beyond tolerances {TOLERANCE}",
            "alpha": ALPHA})
        results.append({"id": exp_id, "model_id": mid,
                        "cmp": compare(board["preds"][mid], board["preds"][champion], n_boot)})
    testable = [r for r in results if not r["cmp"].get("insufficient")]
    rejects = scoring.holm([r["cmp"]["brier"]["p_one_sided"] for r in testable], ALPHA)
    for r, rej in zip(testable, rejects):
        r["holm_significant"] = rej
    out = []
    for r in results:
        c = r["cmp"]
        if c.get("insufficient"):
            verdict, status = "not testable: too few comparable rows", "rejected"
            bad = []
        else:
            bad = deteriorations(c)
            if not r["holm_significant"]:
                verdict, status = "rejected: no reliable improvement over the champion", "rejected"
            elif bad:
                verdict, status = "rejected: better Brier but worse on " + "; ".join(bad), "rejected"
            else:
                verdict, status = "promising: frozen for forward confirmation", "candidate"
        rec = led.append("experiments", {
            "id": r["id"], "status": "completed", "cycle": r["id"].split(":")[0], "problem": problem,
            "model_id": r["model_id"], "champion": champion, "data": "dev walk-forward", "data_fingerprint": data_fp,
            "verdict": verdict, "outcome": status, "comparison": c, "holm_significant": r.get("holm_significant"),
            "deteriorations": bad, "family_size": len(testable)})
        out.append(rec)
        if status == "candidate":
            fit_frozen(ZOO[r["model_id"]], rows)  # proves it fits on the full dev set
            led.append("models", {"id": f"{problem}/{r['model_id']}", "model_id": r["model_id"], "problem": problem,
                                  "status": "candidate",
                                  "frozen_at": now_iso(), "spec_hash": spec_hash(r["model_id"]),
                                  "trained_on": f"dev rows {data_fp}", "experiment": r["id"]})
    return out


def already_tested(led: Ledger, model_id: str, champion: str, data_fp: str, problem: str = PROBLEM) -> dict | None:
    for e in reversed(led.read("experiments")):
        if (e.get("status") == "completed" and e.get("model_id") == model_id and e.get("champion") == champion
                and e.get("problem", PROBLEM) == problem
                and e.get("data_fingerprint") == data_fp and e.get("data") == "dev walk-forward"):
            return e
    return None


# ---------- forward gate ----------

def forward_preds(model_id: str, dev: list[dict], fwd: list[dict], frozen_at: str) -> list[dict]:
    """Frozen-model predictions on forward rows recorded after it froze."""
    rows = [r for r in fwd if r["as_of"] > frozen_at and r["outcome"] is not None]
    for r in rows:
        guard.assert_frozen_before(frozen_at, r["as_of"])
    if not rows:
        return []
    m = ZOO[model_id]
    p, u = m.predict(fit_frozen(m, dev), rows)
    return [{"ticker": r["ticker"], "event_ticker": r["event_ticker"], "month": r["month"], "as_of": r["as_of"],
             "horizon_h": r["horizon_h"], "outcome": r["outcome"], "yes_bid": r["yes_bid"], "yes_ask": r["yes_ask"],
             "mid": r["mid"], "p": None if np.isnan(pi) else float(pi), "unc": None if np.isnan(ui) else float(ui)}
            for r, pi, ui in zip(rows, p, u)]


def forward_gate(led: Ledger, cycle_id: str, dev: list[dict], fwd: list[dict], champion: str, n_boot: int,
                 problem: str = PROBLEM) -> list[dict]:
    out = []
    models = led.latest("models")
    for key, rec in models.items():
        if rec.get("status") != "candidate" or rec.get("problem") != problem:
            continue
        mid = rec.get("model_id", key)
        chal = forward_preds(mid, dev, fwd, rec["frozen_at"])
        champ = forward_preds(champion, dev, fwd, rec["frozen_at"])
        events = len({r["event_ticker"] for r in chal})
        entry = {"model_id": mid, "frozen_at": rec["frozen_at"], "rows": len(chal), "events": events,
                 "needed": {"events": FORWARD_MIN_EVENTS, "rows": FORWARD_MIN_ROWS}}
        if events < FORWARD_MIN_EVENTS or len(chal) < FORWARD_MIN_ROWS:
            entry["state"] = "collecting forward data"
        else:
            c = compare(chal, champ, n_boot)
            entry["comparison"] = c
            bad = deteriorations(c) if not c.get("insufficient") else ["too few comparable rows"]
            if not c.get("insufficient") and c["brier"]["ci"][1] < 0 and not bad:
                entry["state"] = "validated: awaiting approval"
                req = f"promote:{problem}:{mid}:{cycle_id}"
                led.append_once("approvals", {"id": req, "type": "request", "problem": problem, "model_id": mid,
                                              "replaces": champion, "status": "pending", "evidence": c}, "id")
                led.append("models", {**{k: v for k, v in rec.items() if k not in ("hash", "prev", "recorded_at")},
                                      "status": "validated"})
            elif not c.get("insufficient") and c["brier"]["ci"][0] > 0:
                entry["state"] = "retired: worse than the champion on forward data"
                led.append("models", {**{k: v for k, v in rec.items() if k not in ("hash", "prev", "recorded_at")},
                                      "status": "retired", "reason": entry["state"]})
            else:
                entry["state"] = "inconclusive so far: " + ("; ".join(bad) if bad else "interval includes zero")
        led.append("experiments", {"id": f"{cycle_id}:forward:{problem}:{mid}", "status": "completed", "cycle": cycle_id,
                                   "problem": problem, "model_id": mid, "champion": champion,
                                   "data": "forward (recorded after freeze)", "verdict": entry["state"],
                                   "outcome": entry["state"].split(":")[0], "comparison": entry.get("comparison"),
                                   "rows": entry["rows"], "events": events})
        out.append(entry)
    return out


# ---------- approvals and rollback (called only from the approval desk) ----------

def promote(led: Ledger, request_id: str, approver: str) -> dict:
    reqs = led.latest("approvals")
    req = reqs.get(request_id)
    if not req or req.get("type") != "request":
        raise ValueError(f"no approval request {request_id!r}")
    if req.get("status") != "pending":
        raise ValueError(f"request {request_id} is {req.get('status')}, not pending")
    problem = req.get("problem", PROBLEM)
    prev = current_champion(led, problem)
    led.append("approvals", {**{k: v for k, v in req.items() if k not in ("hash", "prev", "recorded_at")},
                             "status": "approved", "decided_by": approver})
    rec = led.append("approvals", {"id": f"champion:{problem}:{now_iso()}", "type": "champion_change", "problem": problem,
                                   "model_id": req["model_id"], "previous": prev, "via": request_id,
                                   "decided_by": approver})
    led.audit(approver, "promote", {"request": request_id, "model": req["model_id"], "previous": prev})
    return rec


def reject(led: Ledger, request_id: str, approver: str, reason: str) -> dict:
    req = led.latest("approvals").get(request_id)
    if not req or req.get("status") != "pending":
        raise ValueError(f"no pending request {request_id!r}")
    led.audit(approver, "reject", {"request": request_id, "reason": reason})
    return led.append("approvals", {**{k: v for k, v in req.items() if k not in ("hash", "prev", "recorded_at")},
                                    "status": "rejected", "decided_by": approver, "reason": reason})


def rollback(led: Ledger, approver: str, to_model: str | None = None, problem: str = PROBLEM) -> dict:
    """Restore the previous champion (or a named earlier one). The history is kept, not rewritten."""
    hist = champion_history(led, problem)
    cur = current_champion(led, problem)
    earlier = [CHAMPION_DEFAULT] + [h["model_id"] for h in hist]
    target = to_model or (hist[-1]["previous"] if hist else None)
    if target is None or target == cur:
        raise ValueError("nothing to roll back to")
    if target not in earlier:
        raise ValueError(f"{target} was never a champion")
    rec = led.append("approvals", {"id": f"champion:{problem}:{now_iso()}", "type": "champion_change", "problem": problem,
                                   "model_id": target, "previous": cur, "via": "rollback", "decided_by": approver})
    led.audit(approver, "rollback", {"problem": problem, "from": cur, "to": target})
    return rec
