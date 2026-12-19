"""Improvement ideas: generated from evidence, ranked, and checked against what was already tried.

Sources, strongest evidence first:
    mistakes     a segment the mistake database found significantly miscalibrated
    diagnostics  a failed or warning self-check
    zoo          an implemented model not yet tested against the current champion on this data
    backlog      methods from the literature and new data sources, with what blocks them

Score = impact x evidence x feasibility, each 0-1, written down so the ranking can be argued with.
An idea already tested and rejected on the same data is not run again: it is listed as "already
tested" with a link to the result, and only becomes eligible when the data changes.
"""

from evolution import arena
from evolution.ledger import Ledger
from evolution.models import ZOO

BACKLOG = [
    # id, title, rationale, impact, evidence, feasibility, status, link
    ("problem_features", "Point-in-time features for payrolls, unemployment and Fed problems",
     "Those problems start market-only; consensus forecasts, claims data or futures-implied rates could add signal.",
     0.6, 0.4, 0.4, "needs code + a validated point-in-time source", ""),
    ("fed_decision", "Add Fed-decision (hold/cut/hike) markets as a multi-outcome problem",
     "Different structure (one event, mutually exclusive outcomes); needs a multi-class scoring path.",
     0.4, 0.4, 0.4, "needs code", "https://docs.kalshi.com"),
    ("alfred_vintages", "Point-in-time macro features from ALFRED vintages",
     "Real-time data vintages remove look-ahead from revised series; needed before any macro feature model.",
     0.6, 0.5, 0.4, "needs approval: free API key requires an account", "https://alfred.stlouisfed.org"),
    ("breakevens", "Treasury breakeven inflation as a CPI feature",
     "Market-implied inflation from nominal vs TIPS yields is public and point-in-time if recorded daily.",
     0.5, 0.4, 0.6, "needs code: daily recorder + feature", "https://home.treasury.gov"),
    ("conformal_cpi", "Conformal prediction intervals for the CPI print",
     "Distribution-free intervals could replace the normal-curve assumption in bracket probabilities.",
     0.5, 0.4, 0.6, "needs code", "https://arxiv.org/abs/2107.07511"),
    ("online_calibration", "Online recalibration updated as forward markets settle",
     "Incremental learning: update calibration weights only with settled forward data, with a decay.",
     0.4, 0.3, 0.5, "needs code + forward data", ""),
    ("quote_anomaly", "Anomaly detector for stale or jumpy quotes",
     "Flags quotes that moved far from the ladder's implied distribution; protects every model downstream.",
     0.4, 0.5, 0.7, "needs code", ""),
    ("regime_cpi", "Regime detection on CPI surprises (Markov switching)",
     "If surprise volatility shifts by regime, bracket widths should too.",
     0.4, 0.3, 0.4, "needs code + longer history", "https://doi.org/10.2307/1912559"),
    ("spa_test", "Hansen SPA test across the whole model zoo",
     "A stronger guard against data snooping than per-cycle Holm when the zoo grows.",
     0.3, 0.6, 0.6, "needs code", "https://doi.org/10.1198/073500105000000063"),
    ("gbm", "Gradient boosting (LightGBM/XGBoost) on quote and macro features",
     "Strong on tabular data, but with ~30 dev months it would overfit; revisit at 2,000+ forward contracts.",
     0.5, 0.2, 0.15, "blocked: too little data; needs an approved new dependency", "https://arxiv.org/abs/1603.02754"),
    ("deep_models", "Neural nets and transformers for multi-horizon forecasting",
     "Need orders of magnitude more observations than APEX has; would be overfit noise today.",
     0.4, 0.1, 0.05, "blocked: data size", "https://arxiv.org/abs/1912.09363"),
    ("rl_sizing", "Reinforcement learning for position sizing in simulation",
     "Only meaningful once a forecaster has a validated edge; optimizing sizing on zero edge learns noise.",
     0.3, 0.1, 0.1, "blocked: no validated edge yet", ""),
    ("sentiment", "Financial news sentiment features",
     "Could help around releases, but good sources are paid or restricted.",
     0.3, 0.2, 0.1, "blocked: licensing and cost need Collin's approval", ""),
    ("hpo_nested", "Hyperparameter search inside nested walk-forward",
     "Tuning on the same dev months used to judge would overfit; only safe nested and trial-counted.",
     0.3, 0.3, 0.4, "needs code", "https://arxiv.org/abs/1907.10902"),
]

PATTERN_TO_MODELS = {
    "stated": ["market_isotonic_v1", "market_beta_v1", "market_binned_v1", "market_platt_v1"],
    "horizon": ["market_platt_horizon_v1", "bayes_logistic_v1"],
    "spread": ["bayes_logistic_v1"],
}


def _rationale(description: str, segments: list[str] | None, wf: float | None, champ: float | None) -> str:
    text = f"Mistake analysis found miscalibration in: {', '.join(segments)}. " if segments else ""
    text += description
    if wf is not None and champ is not None:
        text += f" Walk-forward Brier {wf:.4f} vs champion {champ:.4f}."
    return text


def generate(led: Ledger, champion: str, data_fp: str, patterns: list[dict], diag: list[dict],
             leaderboard: list[dict], problem: str = arena.PROBLEM, problem_name: str = "CPI",
             backlog: bool = True, model_ids: list[str] | None = None) -> list[dict]:
    """Ideas for one forecasting problem. Diagnostics and the backlog are added once (backlog=True)."""
    ideas = []
    tag = "" if problem == arena.PROBLEM else f"{problem}:"
    learnable = [p for p in patterns if p["verdict"].startswith("learnable")]
    boosted = {}
    for p in learnable:
        kind = p["segment"].split()[0]
        for mid in PATTERN_TO_MODELS.get(kind, []):
            boosted.setdefault(mid, []).append(p["segment"])
    board = {r["model_id"]: r for r in leaderboard}
    champ_brier = board.get(champion, {}).get("brier")
    for mid, m in ZOO.items():
        if mid == champion or m.family in ("baseline",) or (model_ids is not None and mid not in model_ids):
            continue
        prior = arena.already_tested(led, mid, champion, data_fp, problem)
        wf = board.get(mid, {}).get("brier")
        gap = (champ_brier - wf) if (champ_brier is not None and wf is not None) else 0.0
        evidence = 0.7 if mid in boosted else 0.35
        impact = min(1.0, max(0.1, 0.4 + gap * 40))
        ideas.append({
            "id": f"test:{tag}{mid}", "problem": problem, "source": "mistakes" if mid in boosted else "zoo",
            "title": f"{problem_name}: test {m.name} against the champion",
            "rationale": _rationale(m.description, boosted.get(mid), wf, champ_brier),
            "impact": impact, "evidence": evidence, "feasibility": 1.0, "runnable": prior is None, "model_id": mid,
            "status": ("already tested on this data: " + prior["verdict"]) if prior else "ready to run",
            "previous_result": prior["id"] if prior else None})
    for d in (diag if backlog else []):
        if d["status"] in ("fail", "warn"):
            ideas.append({"id": f"fix:{d['id']}", "source": "diagnostics", "title": f"Investigate: {d['name']}",
                          "rationale": d["detail"], "impact": 0.7 if d["status"] == "fail" else 0.4, "evidence": 0.9,
                          "feasibility": 0.6, "runnable": False, "status": "needs a fix (reviewed code change)"})
    for p in learnable:
        if not any(p["segment"].split()[0] == k for k in PATTERN_TO_MODELS):
            continue
        ideas.append({"id": f"pattern:{tag}{p['segment']}", "problem": problem, "source": "mistakes",
                      "title": f"{problem_name}: targeted fix for miscalibrated segment '{p['segment']}'",
                      "rationale": f"Stated YES {p['stated_yes']:.1%} vs realized {p['realized_yes']:.1%} over "
                                   f"{p['n']} contracts (z = {p['z']:.2f}).",
                      "impact": 0.6, "evidence": 0.8, "feasibility": 0.5, "runnable": False,
                      "status": "covered by recalibration challengers; segment-specific model needs code"})
    for bid, title, why, imp, ev, fe, status, link in (BACKLOG if backlog else []):
        ideas.append({"id": f"backlog:{bid}", "source": "backlog", "title": title, "rationale": why, "impact": imp,
                      "evidence": ev, "feasibility": fe, "runnable": False, "status": status, "link": link})
    for i in ideas:
        i["score"] = round(i["impact"] * i["evidence"] * i["feasibility"], 4)
    ideas.sort(key=lambda i: -i["score"])
    for rank, i in enumerate(ideas, 1):
        i["rank"] = rank
    return ideas


def select(ideas: list[dict], limit: int, problem: str | None = None) -> list[str]:
    """The highest-scoring runnable ideas (for one problem, if given), up to the experiment limit."""
    return [i["model_id"] for i in ideas if i.get("runnable") and i.get("model_id")
            and (problem is None or i.get("problem", arena.PROBLEM) == problem)][:limit]


def rank(ideas: list[dict]) -> list[dict]:
    ideas.sort(key=lambda i: -i["score"])
    for r, i in enumerate(ideas, 1):
        i["rank"] = r
    return ideas
