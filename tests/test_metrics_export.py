import base64
import json
from datetime import date, datetime, timezone

import pytest

from export_site import encrypt, implied_distribution
from metrics import dsr, expected_max_sharpe, max_drawdown, norm_ppf, psr, sharpe, verdict_from_ci
from pipeline import missed_days
from store import connect


def test_max_drawdown():
    assert max_drawdown([100, 120, 90, 130]) == pytest.approx(-0.25)
    assert max_drawdown([1, 2, 3]) == 0


def test_sharpe_needs_variation():
    assert sharpe([0.01, 0.01, 0.01], 12) is None
    assert sharpe([0.01, 0.03], 1) == pytest.approx(0.02 / 0.0141421356, rel=1e-6)


def test_norm_ppf_round_trip():
    assert norm_ppf(0.975) == pytest.approx(1.959964, abs=1e-5)
    assert norm_ppf(0.01) == pytest.approx(-2.326348, abs=1e-5)


def test_psr_is_half_at_benchmark_and_dsr_penalizes_more_trials():
    assert psr(0.1, 100, 0, 3, sr_benchmark=0.1) == pytest.approx(0.5)
    rets = [0.01, -0.005, 0.02, 0.0, 0.015, -0.01, 0.012, 0.004] * 10
    assert dsr(rets, 1)["dsr"] > dsr(rets, 50)["dsr"]
    assert expected_max_sharpe(1, 0.01) == 0


def test_verdicts():
    assert verdict_from_ci(0.01, 0.05) == "evidence of an edge"
    assert verdict_from_ci(-0.05, 0.01) == "no evidence of an edge"
    assert verdict_from_ci(0.01, 0.05, higher_is_better=False) == "worse than benchmark"


def test_implied_distribution_sums_to_one_and_is_monotone():
    ladder = [{"strike": 0.1, "mid": 0.8}, {"strike": 0.2, "mid": 0.5}, {"strike": 0.3, "mid": 0.55},  # stale quote
              {"strike": 0.4, "mid": 0.1}]
    d = implied_distribution(ladder, "KXCPI")
    assert sum(b["p"] for b in d["buckets"]) == pytest.approx(1.0)
    assert all(b["p"] >= 0 for b in d["buckets"])
    # P(<=0.1)=0.2 at 0.1, (0.1,0.2]=0.3 at 0.2, (0.2,0.3]=0 at 0.3, (0.3,0.4]=0.4 at 0.4, >0.4 = 0.1 at 0.5
    assert d["mean"] == pytest.approx(0.2 * 0.1 + 0.3 * 0.2 + 0.4 * 0.4 + 0.1 * 0.5)


def test_encryption_round_trip():
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    box = encrypt(b'{"x":1}', "correct horse")
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=base64.b64decode(box["salt"]),
                     iterations=box["rounds"]).derive(b"correct horse")
    assert json.loads(AESGCM(key).decrypt(base64.b64decode(box["iv"]), base64.b64decode(box["ct"]), None)) == {"x": 1}


def test_missed_days_found_between_runs():
    con = connect(":memory:")
    for run_id, at, status in (("a", "2026-12-18T13:00:00+00:00", "ok"), ("b", "2026-12-20T13:00:00+00:00", "ok"),
                               ("c", "2026-12-21T13:00:00+00:00", "failed")):
        con.execute("INSERT INTO collection_runs (run_id, recorded_at, status) VALUES (?,?,?)", (run_id, at, status))
    assert missed_days(con, date(2026, 12, 21)) == ["2026-12-19", "2026-12-21"]


def test_push_sends_only_new_errors(monkeypatch):
    import notify_push
    from store import notify
    con = connect(":memory:")
    notify(con, "t1", "error", "collection", "missed 2026-12-19", "a")
    notify(con, "t2", "info", "paper", "bought something", "b")
    sent = []
    monkeypatch.setenv("APEX_NTFY_TOPIC", "test-topic")
    fake = lambda url, data, timeout, headers: sent.append((url, data))  # noqa: E731
    assert notify_push.push_new(con, post=fake) == 1
    assert notify_push.push_new(con, post=fake) == 0  # nothing new the second time
    assert sent == [("https://ntfy.sh/test-topic", b"missed 2026-12-19")]
