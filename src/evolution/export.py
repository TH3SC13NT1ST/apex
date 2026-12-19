"""Write web/public/data/evolution.json for the dashboard's Evolution Engine page.

Every number comes from the ledger or the cycle that just ran. Encryption follows the rest of the
export (APEX_SITE_PASSPHRASE), and the file is listed in the manifest only by the dashboard loader,
which treats it as optional, so the daily pipeline's export is untouched.
"""

from pathlib import Path

from evolution import arena, knowledge, mistakes
from evolution.ledger import Ledger

OUT_DIR = Path("web/public/data")


def payload(led: Ledger, c: dict | None, report_text: str | None) -> dict:
    cycles = [r for r in led.read("cycles") if r.get("status") == "completed"]
    c = c or (cycles[-1] if cycles else None)
    exps = led.read("experiments")
    registered = {e["id"]: e for e in exps if e.get("status") == "registered"}
    completed = [e for e in exps if e.get("status") == "completed"]
    exp_rows = []
    for e in completed:
        reg = registered.get(e["id"], {})
        b = (e.get("comparison") or {}).get("brier") or {}
        exp_rows.append({"id": e["id"], "cycle": e.get("cycle"), "model_id": e.get("model_id"), "data": e.get("data"),
                         "champion": e.get("champion"), "verdict": e.get("verdict"), "outcome": e.get("outcome"),
                         "hypothesis": reg.get("hypothesis"), "success_rule": reg.get("success_rule"),
                         "registered_at": reg.get("recorded_at"), "completed_at": e.get("recorded_at"),
                         "brier_diff": b.get("diff"), "brier_ci": b.get("ci"), "p": b.get("p_one_sided"),
                         "holm": e.get("holm_significant"), "family_size": e.get("family_size"),
                         "n": (e.get("comparison") or {}).get("n"), "events": (e.get("comparison") or {}).get("events")})
    history = []
    for r in cycles:
        lb = {x["model_id"]: x for x in r.get("leaderboard", [])}
        ch = lb.get(r["champion"], {})
        best = min((x for x in r.get("leaderboard", []) if x["model_id"] != r["champion"] and x.get("brier") is not None),
                   key=lambda x: x["brier"], default=None)
        history.append({"cycle": r["id"], "at": r["started_at"], "champion": r["champion"],
                        "champion_brier": ch.get("brier"), "champion_log_loss": ch.get("log_loss"),
                        "champion_ece": ch.get("ece"), "champion_accuracy": ch.get("accuracy"),
                        "best_challenger": best["model_id"] if best else None,
                        "best_challenger_brier": best["brier"] if best else None,
                        "experiments": len(r.get("dev_results", [])),
                        "passed": sum(1 for e in r.get("dev_results", []) if e.get("outcome") == "candidate"),
                        "new_mistakes": r.get("mistakes", {}).get("new"),
                        "forward_rows": r.get("forward_champion", {}).get("n", 0),
                        "diag_fail": sum(1 for d in r.get("diagnostics", []) if d["status"] == "fail"),
                        "diag_warn": sum(1 for d in r.get("diagnostics", []) if d["status"] == "warn"),
                        "seconds": r.get("seconds")})
    diag_all = led.read("diagnostics")
    issues = {}
    for d in diag_all:
        key = d["id"].split(":", 1)[1] if ":" in d["id"] else d["id"]
        issues.setdefault(key, []).append(d)
    issue_rows = []
    for key, ds in issues.items():
        bad = [d for d in ds if d["status"] in ("fail", "warn")]
        if bad:
            issue_rows.append({"check": key, "name": bad[0]["name"], "first_seen": bad[0]["cycle"],
                               "last_seen": bad[-1]["cycle"], "status": "resolved" if ds[-1]["status"] in ("ok", "skipped") else "open",
                               "detail": bad[-1]["detail"]})
    kn = list(led.latest("knowledge").values())
    reports_dir = led.root / "reports"
    reports = sorted([p.stem for p in reports_dir.glob("*.md")], reverse=True) if reports_dir.exists() else []
    hist_champ = arena.champion_history(led)
    models = []
    for mid, rec in led.latest("models").items():
        models.append({k: rec.get(k) for k in ("id", "status", "frozen_at", "spec_hash", "experiment", "reason",
                                               "recorded_at", "trained_on")})
    approvals = [r for r in led.latest("approvals").values() if r.get("type") == "request"]
    return {
        "generated_at": c["started_at"] if c else None,
        "problem": arena.PROBLEM,
        "champion": arena.current_champion(led),
        "champion_history": [{k: h.get(k) for k in ("model_id", "previous", "via", "decided_by", "recorded_at")}
                             for h in hist_champ],
        "schedule": {"weekday": "Sunday", "time": "09:00", "timezone": "America/Chicago",
                     "next_run": c.get("next_run") if c else None},
        "latest": None if not c else {k: c.get(k) for k in (
            "id", "trigger", "started_at", "seconds", "data_fingerprint", "dev", "forward_rows", "leaderboard",
            "forward_champion", "diagnostics", "data_quality", "patterns", "research", "knowledge", "ideas",
            "selected", "queued", "forward", "learned", "weaknesses", "plan", "trials_all_time", "steps")},
        "history": history,
        "experiments": exp_rows[::-1],
        "trials_all_time": len(registered),
        "mistakes": mistakes.summary(led),
        "issues": issue_rows,
        "knowledge": sorted([{k: x.get(k) for k in ("id", "kind", "title", "authors", "year", "link", "summary",
                                                     "status", "source", "applied_in", "published")} for x in kn],
                            key=lambda x: (x["kind"], str(x.get("year") or x.get("published") or ""))),
        "knowledge_stats": knowledge.stats(led),
        "models": models,
        "approvals": approvals[::-1],
        "reports": reports,
        "report_latest": report_text,
        "ledger": {s: r["records"] for s, r in led.verify().items()},
        "ledger_ok": all(r["ok"] for r in led.verify().values()),
        "guardrails": ["All trading is simulated; APEX has no brokerage connection.",
                       "The locked CPI holdout (events closing on or after 2025-09-01) is never read.",
                       "Challengers are never promoted automatically; promotion and rollback need Collin's approval.",
                       "Every experiment is pre-registered and kept, failures included; results are append-only and hash-chained.",
                       "No paid APIs or compute without approval; each cycle has a 30-minute budget and an 8-experiment cap."],
    }


def export(led: Ledger, c: dict | None = None, report_text: str | None = None, out_dir: Path = OUT_DIR) -> str:
    import export_site
    if report_text is None:
        rd = led.root / "reports"
        files = sorted(rd.glob("*.md")) if rd.exists() else []
        report_text = files[-1].read_text(encoding="utf-8") if files else None
    export_site.write("evolution", payload(led, c, report_text), out_dir)
    return str(out_dir / "evolution.json")
