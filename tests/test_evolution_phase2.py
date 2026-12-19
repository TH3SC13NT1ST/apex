"""Evolution Engine phase 2: dev-period price history for more problems, the problem registry, and the
automated fix sessions (isolated branch, scope rules, never merged)."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

os.environ["APEX_EVOLUTION_SKIP_TESTS"] = "1"

from evolution import fixer, guard, history, problems  # noqa: E402
from evolution.ledger import Ledger  # noqa: E402
from evolution.models import ZOO  # noqa: E402


def candle(end, bid, ask):
    return {"end_period_ts": end, "yes_bid": {"close": bid}, "yes_ask": {"close": ask}}


def test_price_at_uses_only_candles_that_ended():
    cs = [candle(100, "0.40", "0.44"), candle(200, "0.50", "0.54"), candle(300, "0.90", "0.94")]
    p = history.price_at(cs, 250)
    assert p["candle_end_ts"] == 200 and abs(p["mid"] - 0.52) < 1e-9
    assert history.price_at(cs, 99) is None
    assert history.price_at([candle(100, "41", "45")], 100)["yes_ask"] == pytest.approx(0.45)  # cents archive
    assert history.price_at([candle(100, "0.5", "0.4")], 100) is None  # crossed book


def write_market(settled, cand, ticker, close, result, mid_at):
    close_dt = datetime.fromisoformat(close)
    cs = [candle(int((close_dt - timedelta(hours=h)).timestamp()), f"{mid_at - 0.02:.2f}", f"{mid_at + 0.02:.2f}")
          for h in (30, 2)]
    (cand / f"{ticker}.json").write_text(json.dumps({"candlesticks": cs}), encoding="utf-8")
    return {"ticker": ticker, "event_ticker": ticker.rsplit("-", 1)[0], "close_time": close, "result": result}


def test_snapshot_rows_skip_holdout_markets(tmp_path):
    settled, cand = tmp_path / "settled", tmp_path / "candles"
    settled.mkdir(), cand.mkdir()
    mk = [write_market(settled, cand, "KXU3-24MAR-T4.0", "2024-03-08T13:30:00+00:00", "yes", 0.6),
          write_market(settled, cand, "KXU3-25OCT-T4.2", "2025-10-03T12:30:00+00:00", "no", 0.3)]
    (settled / "KXU3_historical_1.json").write_text(json.dumps({"markets": mk}), encoding="utf-8")
    assert [m["ticker"] for m in history.dev_markets("KXU3", settled)] == ["KXU3-24MAR-T4.0"]
    rows = history.snapshot_rows("KXU3", cand, settled)
    assert {r["horizon_h"] for r in rows} == {24, 1} and all(r["outcome"] == 1 for r in rows)
    assert all(not guard.is_holdout(r["close_time"]) for r in rows)
    r24 = next(r for r in rows if r["horizon_h"] == 24)
    assert r24["candle_end_ts"] <= datetime.fromisoformat(r24["as_of"]).timestamp()  # no look-ahead


def test_fetch_never_downloads_holdout_or_overwrites(tmp_path, monkeypatch):
    settled, cand = tmp_path / "settled", tmp_path / "candles"
    settled.mkdir(), cand.mkdir()
    mk = [{"ticker": "KXFED-24JUN-T5.50", "event_ticker": "KXFED-24JUN", "close_time": "2024-06-12T18:00:00Z",
           "open_time": "2024-05-01T00:00:00Z", "result": "yes"},
          {"ticker": "KXFED-25DEC-T4.00", "event_ticker": "KXFED-25DEC", "close_time": "2025-12-10T19:00:00Z",
           "open_time": "2025-11-01T00:00:00Z", "result": "no"}]
    (settled / "KXFED_historical_1.json").write_text(json.dumps({"markets": mk}), encoding="utf-8")
    monkeypatch.setattr(history, "SETTLED_DIR", settled)
    monkeypatch.setattr(history, "CANDLES_DIR", cand)
    asked = []

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"candlesticks": []}

    def fake_get(url, **kw):
        asked.append(url)
        return Resp()
    history.fetch(["KXFED"], get=fake_get, sleep=lambda s: None)
    assert asked and all("25DEC" not in u for u in asked)
    n = len(asked)
    history.fetch(["KXFED"], get=fake_get, sleep=lambda s: None)
    assert len(asked) == n  # already on disk: not fetched again


def test_problem_registry_and_model_features():
    assert set(problems.PROBLEMS) >= {"kalshi_cpi_brackets", "kalshi_payrolls_brackets", "kalshi_fed_rate_brackets"}
    cpi, pay = problems.PROBLEMS["kalshi_cpi_brackets"], problems.PROBLEMS["kalshi_payrolls_brackets"]
    assert "nowcast_normal_v1" in problems.models_for(cpi, ZOO)
    pay_models = problems.models_for(pay, ZOO)
    assert "market_mid_v1" in pay_models and "nowcast_normal_v1" not in pay_models
    assert not problems.usable([])


def test_scope_rules_for_fix_branches():
    assert fixer.scope_problems(["src/evolution/scoring.py", "tests/test_x.py", "FIX_NOTES.md"]) == []
    assert any("protected" in r for r in fixer.scope_problems(["data/apex.db"]))
    assert any("protected" in r for r in fixer.scope_problems(["scripts/evolution_weekly.cmd", "tests/t.py"]))
    assert any("without adding" in r for r in fixer.scope_problems(["src/evolution/arena.py"]))
    assert fixer.scope_problems(["FIX_NOTES.md"]) == []  # an explanation only (data problem) is allowed


def ledger_with_failure(tmp_path, check="fees", status="fail"):
    led = Ledger(tmp_path / "ev")
    led.append("cycles", {"id": "C1", "status": "completed"})
    led.append("diagnostics", {"id": f"C1:{check}", "cycle": "C1", "name": check, "status": status,
                               "detail": "paper fee mismatch on 2 trades", "evidence": {"n": 2}})
    led.append("diagnostics", {"id": "C1:ledger", "cycle": "C1", "name": "ledger", "status": "fail", "detail": "x"})
    return led


def test_open_issues_only_fixable_failures(tmp_path):
    issues = fixer.open_issues(ledger_with_failure(tmp_path))
    assert [i["check"] for i in issues] == ["fees"]  # ledger tampering is never handed to an automated fix
    assert fixer.open_issues(ledger_with_failure(tmp_path / "b", status="warn")) == []


def test_dry_run_writes_nothing_and_prompt_has_rules(tmp_path):
    led = ledger_with_failure(tmp_path)
    before = len(led.read("approvals"))
    res = fixer.run(led, dry_run=True, claude="unused")
    assert res[0]["status"] == "dry run" and len(led.read("approvals")) == before
    p = res[0]["prompt"]
    assert "regression test" in p and "never edit anything under data/" in p and "Do not push or merge" in p


FAKE_CLAUDE = r'''
import pathlib, subprocess, sys
assert "--disallowedTools" in sys.argv and "Bash(git push:*)" in sys.argv and "dontAsk" in sys.argv
pathlib.Path("src").mkdir(exist_ok=True)
pathlib.Path("src/fees.py").write_text("FEE = 0.07\n")
pathlib.Path("tests").mkdir(exist_ok=True)
pathlib.Path("tests/test_fees.py").write_text("def test_fee():\n    assert True\n")
pathlib.Path("FIX_NOTES.md").write_text("Root cause: rounding.\n")
subprocess.run(["git", "add", "-A"], check=True)
subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "fix fees"], check=True)
'''


def test_fix_session_in_isolated_branch_is_recorded_not_merged(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    g = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True).stdout  # noqa: E731
    g("init", "-q", "-b", "main")
    (repo / "README.md").write_text("x\n")
    g("add", "-A")
    g("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base")
    fake = tmp_path / "fake_claude.py"
    fake.write_text(FAKE_CLAUDE)
    monkeypatch.setattr(fixer, "REPO", repo)
    monkeypatch.setattr(fixer, "WORKTREES", tmp_path / "wts")
    monkeypatch.setattr(fixer, "LOG_DIR", tmp_path / "logs")
    seen = {}

    def validator(wt, base_sha, check, py):
        files = fixer.git("diff", "--name-only", f"{base_sha}..HEAD", cwd=wt).splitlines()
        seen["files"] = files
        return not fixer.scope_problems(files), fixer.scope_problems(files), {"tests": "1 passed"}
    led = ledger_with_failure(tmp_path)
    now = datetime(2026, 12, 20, 15, tzinfo=timezone.utc)
    res = fixer.run(led, push=False, claude=str(fake), now=now, validator=validator)
    assert res[0]["status"] == "validated (not pushed)", res[0]
    assert "src/fees.py" in seen["files"] and "tests/test_fees.py" in seen["files"]
    assert g("rev-parse", "--abbrev-ref", "HEAD").strip() == "main"
    assert "fix fees" not in g("log", "--oneline", "main")  # nothing merged into the base branch
    assert "fix fees" in g("log", "--oneline", "evolution-fix/fees-20261220")
    assert not (tmp_path / "wts" / "evolution-fix-fees-20261220").exists()  # worktree cleaned up, branch kept
    rec = led.latest("approvals")["fix:evolution-fix/fees-20261220"]
    assert rec["type"] == "fix" and "rounding" in rec["summary"]
    assert any(a["action"] == "fix_session_end" for a in led.read("audit"))
    assert fixer.run(led, push=False, claude=str(fake), now=now + timedelta(days=1), validator=validator) == []


def test_frequency_observers_never_see_the_future():
    from evolution import frequency
    dec = 1_700_000_000
    assert frequency.last_look(dec, None) == dec
    assert frequency.last_look(dec, 300) <= dec and dec - frequency.last_look(dec, 300) < 300
    d = frequency.last_look(dec, 86400)
    assert d <= dec and dec - d < 86400 and (d - frequency.DAILY_ANCHOR_S) % 86400 == 0
    cs = [candle(dec - 600, "0.40", "0.42"), candle(dec - 60, "0.60", "0.62"), candle(dec + 60, "0.90", "0.92")]
    assert frequency.observation(cs, dec)[0] == pytest.approx(0.61)
    seen = frequency.observation(cs, frequency.last_look(dec, 3600))[1]
    assert seen is None or seen <= frequency.last_look(dec, 3600)
