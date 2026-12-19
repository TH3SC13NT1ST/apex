"""The weekly improvement report: Markdown for reading, JSON for the dashboard.

Written from the cycle's own results only. If nothing was validated, it says so in the first line.
"""

from evolution.ledger import Ledger


def _f(v, d=4):
    return "-" if v is None else f"{v:.{d}f}"


def _pct(v):
    return "-" if v is None else f"{v * 100:.1f}%"


def build(c: dict, prev: dict | None) -> str:
    champ = c["champion"]
    board = {r["model_id"]: r for r in c["leaderboard"]}
    cb = board.get(champ, {})
    dev = [e for e in c["dev_results"]]
    passed = [e for e in dev if e["outcome"] == "candidate"]
    failed = [e for e in dev if e["outcome"] != "candidate"]
    validated = [f for f in c["forward"] if f["state"].startswith("validated")]
    L = []
    L.append(f"# APEX weekly research report: {c['id']}")
    L.append("")
    L.append(f"Run {c['started_at']} ({c['trigger']}), {c['seconds']:.1f} s. Champion: **{champ}**.")
    L.append("")
    if validated:
        L.append(f"**Result: {len(validated)} challenger(s) passed both development and forward validation and await "
                 f"your approval.** Nothing was promoted automatically.")
    elif passed:
        L.append(f"**Result: no improvement demonstrated yet.** {len(passed)} challenger(s) passed the development gate "
                 f"and are frozen for forward confirmation; that needs settled markets recorded after today.")
    else:
        L.append("**Result: no improvement was demonstrated this week.** No challenger beat the champion reliably.")
    L.append("")
    L.append("## 1. What APEX learned")
    for k in c.get("learned", []) or ["Nothing new beyond the results below."]:
        L.append(f"- {k}")
    L.append("")
    L.append("## 2. Mistakes made")
    ms = c["mistakes"]
    L.append(f"- New mistake records this cycle: {ms['new']} (total on file {ms['summary']['total']}, "
             f"of which {ms['summary']['confident_misses']} confident misses).")
    for cause, n in sorted(ms["summary"]["by_cause"].items(), key=lambda kv: -kv[1]):
        L.append(f"  - {cause}: {n}")
    L.append("")
    L.append("## 3. What caused them")
    pats = c["patterns"]
    learn = [p for p in pats if p["verdict"].startswith("learnable")]
    if learn:
        for p in learn:
            L.append(f"- **{p['segment']}**: stated YES {_pct(p['stated_yes'])}, realized {_pct(p['realized_yes'])} "
                     f"over {p['n']} contracts (z = {p['z']:.2f}, p = {p['p_value']:.3f}). {p['verdict']}.")
    else:
        L.append("- No segment's misses differ from the champion's stated probabilities by more than chance "
                 "(Benjamini-Hochberg, q = 0.10). The misses are consistent with ordinary uncertainty, so no retraining is warranted.")
    L.append("")
    L.append("## 4. New research discoveries")
    r = c["research"]
    L.append(f"- Papers found by the weekly search: {r.get('found', 0)}, new to the library: {r.get('new', 0)} "
             f"(stored as *retrieved, not yet read*). Errors: {', '.join(r.get('errors', [])) or 'none'}.")
    L.append(f"- Library: {c['knowledge']['papers_summarized']} papers summarized, "
             f"{c['knowledge']['papers_retrieved_unread']} retrieved and unread, {c['knowledge']['total']} entries in all.")
    L.append("")
    L.append("## 5. Models and strategies tested")
    L.append("")
    L.append("Walk-forward on development months (holdout locked). Lower Brier and log loss are better.")
    L.append("")
    L.append("| Model | Family | Rows | Brier | Log loss | Accuracy | ECE | Trades | P&L/contract |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for row in c["leaderboard"]:
        d = row["decisions"]
        L.append(f"| {row['name']}{' (champion)' if row['model_id'] == champ else ''} | {row['family']} | {row['n']} | "
                 f"{_f(row['brier'])} | {_f(row['log_loss'])} | {_pct(row['accuracy'])} | {_f(row['ece'], 3)} | "
                 f"{d.get('trades', 0)} | {'-' if d.get('pnl_per_contract') is None else f'{d['pnl_per_contract'] * 100:+.1f}c'} |")
    L.append("")
    probs = c.get("problems") or {}
    if len(probs) > 1:
        L.append("")
        L.append("All forecasting problems (walk-forward on each problem's development months; each has its own champion):")
        L.append("")
        L.append("| Problem | Dev contracts / releases | Champion | Champion Brier | Best alternative | Its Brier | Tested | Passed |")
        L.append("|---|---|---|---|---|---|---|---|")
        res = {e["id"]: e for e in c["dev_results"]}
        for pid, pr in probs.items():
            lb = pr["leaderboard"]
            ch = next((r for r in lb if r["model_id"] == pr["champion"]), {})
            alt = next((r for r in lb if r["model_id"] != pr["champion"] and r.get("brier") is not None), {})
            tested = [res[i] for i in pr["dev_results"] if i in res]
            L.append(f"| {pr['name']} | {pr['dev']['rows']} / {pr['dev']['events']} | {pr['champion']} | {_f(ch.get('brier'))} | "
                     f"{alt.get('name', '-')} | {_f(alt.get('brier'))} | {len(tested)} | "
                     f"{sum(1 for e in tested if e['outcome'] == 'candidate')} |")
        for pid, why in (c.get("skipped_problems") or {}).items():
            L.append(f"| {pid} | not modeled: {why} | | | | | | |")
    L.append("")
    L.append("## 6. Bugs discovered and fixed")
    for d in c["diagnostics"]:
        if d["status"] in ("fail", "warn"):
            L.append(f"- **{d['status'].upper()}** {d['name']}: {d['detail']}")
    if not any(d["status"] in ("fail", "warn") for d in c["diagnostics"]):
        L.append("- All self-checks passed: " + ", ".join(d["name"] for d in c["diagnostics"] if d["status"] == "ok") + ".")
    L.append("- Fixes are proposed as reviewed code changes, never applied automatically.")
    L.append("")
    L.append("## 7. Improvements that passed validation")
    if not passed and not validated:
        L.append("- None.")
    for e in passed:
        b = e["comparison"]["brier"]
        L.append(f"- {e.get('problem', '')} / {e['model_id']}: dev Brier difference {b['diff']:+.4f} (95% CI {b['ci'][0]:+.4f} to {b['ci'][1]:+.4f}), "
                 f"Holm-significant across {e['family_size']} tests. Frozen; awaiting forward data.")
    for f in validated:
        L.append(f"- {f['model_id']}: also beat the champion on {f['rows']} forward contracts. **Awaiting your approval.**")
    L.append("")
    L.append("## 8. Improvements that failed validation")
    if not failed:
        L.append("- None tested this cycle (every implemented idea was already tested on this exact data).")
    for e in failed:
        cmp_ = e.get("comparison") or {}
        b = cmp_.get("brier")
        extra = f" (Brier diff {b['diff']:+.4f}, CI {b['ci'][0]:+.4f} to {b['ci'][1]:+.4f}, p = {b['p_one_sided']:.3f})" if b else ""
        L.append(f"- {e.get('problem', '')} / {e['model_id']}: {e['verdict']}{extra}")
    for f in c["forward"]:
        if not f["state"].startswith("validated"):
            L.append(f"- Forward check, {f.get('problem', '')} / {f['model_id']}: {f['state']} ({f['rows']} contracts / {f['events']} releases so far; "
                     f"needs {f['needed']['rows']} / {f['needed']['events']}).")
    L.append("")
    L.append("## 9. Change in predictive performance")
    if prev:
        pb = {r["model_id"]: r for r in prev.get("leaderboard", [])}
        old = pb.get(prev.get("champion"), {})
        L.append(f"- Champion last cycle: {prev.get('champion')} (Brier {_f(old.get('brier'))}); "
                 f"this cycle: {champ} (Brier {_f(cb.get('brier'))}).")
        if prev.get("data_fingerprint") == c["data_fingerprint"] and prev.get("champion") == champ:
            L.append("- Same development data and same champion as last cycle, so dev scores are unchanged by construction. "
                     "Real change can only come from forward data.")
    else:
        L.append(f"- First cycle: baseline recorded. Champion Brier {_f(cb.get('brier'))}, log loss {_f(cb.get('log_loss'))}, "
                 f"ECE {_f(cb.get('ece'), 3)} on {cb.get('n')} dev contracts.")
    fw = c.get("forward_champion", {})
    L.append(f"- Forward (live-recorded, settled) contracts scored for the champion: {fw.get('n', 0)}.")
    L.append(f"- Decision coverage vs accuracy: the champion answers every contract (coverage 100%, accuracy "
             f"{_pct(cb.get('accuracy'))}); see the dashboard's coverage curve for abstention trade-offs.")
    L.append("")
    L.append("## 10. Remaining weaknesses")
    for w in c.get("weaknesses", []):
        L.append(f"- {w}")
    L.append("")
    L.append("## 11. Research plan for next week")
    for i in c["plan"]:
        L.append(f"- {i}")
    L.append("")
    L.append(f"Ideas ranked this cycle: {len(c['ideas'])}. Experiments registered all-time: {c['trials_all_time']} "
             f"(every one counts toward the multiple-testing burden, failures included).")
    return "\n".join(L) + "\n"


def save(led: Ledger, c: dict, text: str) -> str:
    d = led.root / "reports"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{c['id']}.md"
    path.write_text(text, encoding="utf-8")
    return str(path)
