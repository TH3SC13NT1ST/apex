"""Automated fixes: turn a failed self-check into a reviewed branch, never a silent change.

    python src/evolve.py fix [--dry-run] [--no-push] [--max 2]

Runs after the weekly cycle (scripts/evolution_weekly.cmd). For each open, fixable issue:

1. Reproduce: the issue record carries the failing check, its evidence and the command that shows it.
2-4. A headless Claude Code session works in an ISOLATED git worktree on a new branch
   `evolution-fix/<check>-<date>`. It may read and edit code there, run the test suite and commit.
   It cannot push, merge, fetch web pages or use any other tool (permission mode "dontAsk" with an
   explicit allow-list), and it has no access to data/.
5-6. It must add a regression test. Then THIS script, not the session, validates independently:
   the branch has commits; it touches no data, CI or scheduler files; the full test suite passes;
   the secrets scan passes; and the original check, re-run against the real data with the branch's
   code, no longer fails.
7. Everything is recorded in the ledger (approvals stream, type "fix") and logs/fixes/.
8. Only a branch that passes every step is pushed, with a compare link for review. Nothing is merged.

Not auto-fixable by design: a broken ledger chain (that is evidence of tampering, so it is reported, not
"repaired"); research warnings such as overfitting or calibration drift (those become experiments);
collection gaps (the laptop was off, not a code bug).
"""

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from evolution.ledger import Ledger, now_iso

REPO = Path(__file__).resolve().parents[2]
WORKTREES = REPO.parent / "apex-worktrees"
LOG_DIR = REPO / "logs" / "fixes"
FIXABLE = {"tests", "predictions", "fees", "leakage", "holdout", "secrets", "data"}
PROTECTED = ("data/", "web/public/data/", ".github/", "scripts/", ".env")
SESSION_TIMEOUT_S = 30 * 60
RETRY_AFTER = timedelta(days=7)


def git(*args, cwd: Path | None = None, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=cwd or REPO, capture_output=True, text=True, timeout=120)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def python_exe() -> str:
    venv = REPO / ".venv" / "Scripts" / "python.exe"
    return str(venv) if venv.exists() else sys.executable


def claude_exe() -> str | None:
    found = shutil.which("claude")
    if found:
        return found
    for cand in (Path.home() / ".local" / "bin" / "claude.exe", Path.home() / ".local" / "bin" / "claude"):
        if cand.exists():
            return str(cand)
    return None


def open_issues(led: Ledger) -> list[dict]:
    """Failing, fixable checks from the most recent cycle."""
    cycles = [r for r in led.read("cycles") if r.get("status") == "completed"]
    if not cycles:
        return []
    last = cycles[-1]["id"]
    out = []
    for d in led.read("diagnostics"):
        if d.get("cycle") == last and d["status"] == "fail" and d["id"].split(":", 1)[1] in FIXABLE:
            out.append({"check": d["id"].split(":", 1)[1], "name": d["name"], "detail": d["detail"],
                        "evidence": d.get("evidence", {}), "cycle": last})
    return out


def recently_attempted(led: Ledger, check: str, now: datetime) -> bool:
    for r in led.read("approvals"):
        if r.get("type") == "fix" and r.get("check") == check:
            if now - datetime.fromisoformat(r["recorded_at"]) < RETRY_AFTER:
                return True
    return False


def build_prompt(issue: dict, py: str) -> str:
    ev = json.dumps(issue["evidence"], default=str)[:3000]
    return f"""You are fixing one problem found by APEX's automated self-checks. You are in an isolated git
worktree of the APEX repository on a fresh branch. APEX is a simulated-only quantitative research
project: never add trading, order placement, account access or network calls.

Failed check: {issue['name']} (id "{issue['check']}")
Finding: {issue['detail']}
Evidence (JSON): {ev}
The check is implemented in src/evolution/diagnostics.py; run the tests with:
  {py} -m pytest -q -p no:cacheprovider

Do this, in order:
1. Reproduce the problem from the code (the data/ folder is not available here; reason from the evidence).
2. Find the root cause. If the cause is the data or the outside world rather than the code (for example a
   genuinely bad quote from the exchange), do NOT change logic to hide it: write your explanation to
   FIX_NOTES.md, commit it, and stop.
3. Otherwise make the smallest correct fix in the code.
4. Add a regression test under tests/ that fails without your fix and passes with it.
5. Run the full test suite until it passes.
6. Write FIX_NOTES.md: problem, root cause, fix, test added, anything uncertain.
7. Commit everything with a clear message. Run `git add -A` and `git commit -m "..."` as two separate
   commands (no `&&` chains; prefer the Bash tool). Do not push or merge.

Rules: never edit anything under data/, web/public/data/, .github/ or scripts/; never weaken, skip or delete
a test or a safeguard to make a check pass; never change evaluation results or thresholds to look better.
"""


def compare_url(base: str, branch: str) -> str | None:
    url = git("remote", "get-url", "origin", check=False)
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url)
    return f"https://github.com/{m.group(1)}/compare/{base}...{branch}?expand=1" if m else None


def scope_problems(changed: list[str]) -> list[str]:
    """What is wrong with a fix branch's file list, before any test is run."""
    out = []
    bad = [f for f in changed if f.startswith(PROTECTED)]
    if bad:
        out.append(f"touches protected files: {bad}")
    code_change = [f for f in changed if f.endswith(".py") and not f.startswith("tests/")]
    if code_change and not any(f.startswith("tests/") for f in changed):
        out.append("changes code without adding or changing a test")
    return out


def validate(wt: Path, base_sha: str, check: str, py: str) -> tuple[bool, list[str], dict]:
    """Independent checks on the session's branch. Returns (ok, reasons, facts)."""
    reasons, facts = [], {}
    commits = git("rev-list", f"{base_sha}..HEAD", cwd=wt, check=False).split()
    facts["commits"] = len(commits)
    if not commits:
        return False, ["the session made no commit"], facts
    changed = git("diff", "--name-only", f"{base_sha}..HEAD", cwd=wt).splitlines()
    facts["files"] = changed
    reasons += scope_problems(changed)
    env = {**os.environ, "APEX_EVOLUTION_SKIP_TESTS": "1", "PYTHONIOENCODING": "utf-8"}
    t = subprocess.run([py, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=wt, capture_output=True, text=True,
                       timeout=900, env=env)
    facts["tests"] = (t.stdout.strip().splitlines() or [""])[-1]
    if t.returncode != 0:
        reasons.append(f"test suite fails: {facts['tests']}")
    # Re-run the original check with the branch's code against the real data (read-only), from the main repo.
    d = subprocess.run([py, str(wt / "src" / "evolve.py"), "diagnose", "--json"], cwd=REPO, capture_output=True,
                       text=True, timeout=900, env=env)
    try:
        after = {x["id"]: x for x in json.loads(d.stdout)}
        facts["check_after"] = after.get(check, {}).get("status")
        if facts["check_after"] == "fail":
            reasons.append(f"check '{check}' still fails: {after[check]['detail']}")
        secrets = after.get("secrets", {}).get("status")
    except (json.JSONDecodeError, KeyError):
        reasons.append("could not re-run the diagnostics with the branch's code")
        secrets = None
    if secrets == "fail":
        reasons.append("secrets scan fails on the branch")
    return not reasons, reasons, facts


def run(led: Ledger | None = None, max_fixes: int = 2, push: bool = True, dry_run: bool = False,
        claude: str | None = None, now: datetime | None = None, issues: list[dict] | None = None,
        validator=None) -> list[dict]:
    led = led or Ledger()
    now = now or datetime.now(timezone.utc)
    issues = open_issues(led) if issues is None else issues
    todo = [i for i in issues if not recently_attempted(led, i["check"], now)][:max_fixes]
    results = []
    if not todo:
        return results
    claude = claude or claude_exe()
    py = python_exe().replace("\\", "/")
    base = git("rev-parse", "--abbrev-ref", "HEAD")
    base_sha = git("rev-parse", "HEAD")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    for issue in todo:
        branch = f"evolution-fix/{issue['check']}-{now:%Y%m%d}"
        rec = {"id": f"fix:{branch}", "type": "fix", "check": issue["check"], "issue": issue["detail"],
               "branch": branch, "base": base, "base_sha": base_sha}
        if dry_run:
            results.append({**rec, "status": "dry run", "prompt": build_prompt(issue, py)})
            continue
        if not claude:
            led.append("approvals", {**rec, "status": "skipped: Claude Code CLI not found"})
            continue
        wt = WORKTREES / branch.replace("/", "-")
        git("worktree", "add", "-b", branch, str(wt), base_sha)
        led.audit("evolution-fixer", "fix_session_start", {"check": issue["check"], "branch": branch})
        shell = ["git status:*", "git diff:*", "git add:*", "git commit:*", "git log:*", f"{py} -m pytest:*"]
        # On Windows Claude Code may run shell commands through either its Bash or its PowerShell tool.
        allowed = ["Read", "Edit", "Write", "Glob", "Grep", *[f"{t}({c})" for t in ("Bash", "PowerShell") for c in shell]]
        prefix = [sys.executable, claude] if claude.endswith(".py") else [claude]  # .py: a stand-in, for tests
        cmd = [*prefix, "-p", build_prompt(issue, py), "--permission-mode", "dontAsk", "--allowedTools", *allowed,
               "--disallowedTools", "Bash(git push:*)", "Bash(git merge:*)", "PowerShell(git push:*)",
               "PowerShell(git merge:*)", "WebFetch", "WebSearch",
               "--strict-mcp-config", "--no-session-persistence"]
        log = LOG_DIR / f"{branch.replace('/', '-')}.log"
        try:
            with log.open("w", encoding="utf-8") as f:
                code = subprocess.call(cmd, cwd=wt, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                                       timeout=SESSION_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            code = "timeout"
        if git("status", "--porcelain", cwd=wt, check=False):  # the session left changes uncommitted
            git("add", "-A", cwd=wt, check=False)
            git("-c", "user.name=APEX evolution fixer", "-c", "user.email=apex-fixer@localhost", "commit", "-q", "-m",
                f"Automated fix attempt for check '{issue['check']}' (committed by the fixer)", cwd=wt, check=False)
        ok, reasons, facts = (validator or validate)(wt, base_sha, issue["check"], py)
        notes = (wt / "FIX_NOTES.md").read_text(encoding="utf-8")[:2000] if (wt / "FIX_NOTES.md").exists() else ""
        status = "ready for review" if ok else "failed validation"
        url = None
        if ok and push:
            p = subprocess.run(["git", "push", "-u", "origin", branch], cwd=wt, capture_output=True, text=True, timeout=180)
            if p.returncode == 0:
                url = compare_url(base, branch)
            else:
                status = "validated, push failed"
                reasons.append(p.stderr.strip()[-300:])
        elif ok:
            status = "validated (not pushed)"
        rec.update(status=status, session_exit=code, reasons=reasons, tests=facts.get("tests"), facts=facts,
                   summary=notes, compare_url=url, log=str(log))
        led.append("approvals", rec)
        led.audit("evolution-fixer", "fix_session_end", {"check": issue["check"], "branch": branch, "status": status})
        git("worktree", "remove", "--force", str(wt), check=False)  # the branch (and its commits) is kept
        results.append(rec)
    return results


def main(argv: list[str]) -> int:
    n = int(argv[argv.index("--max") + 1]) if "--max" in argv else 2
    res = run(max_fixes=n, push="--no-push" not in argv, dry_run="--dry-run" in argv)
    if not res:
        print("no fixable issue open (or each was attempted in the last 7 days)")
    for r in res:
        print(f"{r['check']}: {r['status']} {r.get('compare_url') or ''}")
        for why in r.get("reasons", []):
            print(f"   - {why}")
        if r.get("prompt"):
            print(r["prompt"])
    return 0
