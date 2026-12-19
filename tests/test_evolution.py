"""Evolution Engine: ledger integrity, holdout guard, scoring, walk-forward, champion/challenger gates,
mistake analysis, idea ranking, the research library and a full cycle on synthetic data."""

import json
import os
import random
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

os.environ["APEX_EVOLUTION_SKIP_TESTS"] = "1"

from evolution import arena, cycle, dataset, diagnostics, guard, ideas, knowledge, mistakes, models, scoring  # noqa: E402
from evolution import export as evo_export  # noqa: E402
from evolution.ledger import Ledger  # noqa: E402


# ---------- synthetic data ----------

def synth_rows(n_months=30, strikes=8, seed=0, bias=0.0, start=datetime(2020, 1, 12, 12, 25, tzinfo=timezone.utc)):
    """Markets whose true probability is known. `bias` shifts the quoted mid away from the truth."""
    rng = random.Random(seed)
    rows = []
    for m in range(n_months):
        close = start + timedelta(days=30.4 * m)
        ev = f"KXCPI-SYN{m:02d}"
        for k in range(strikes):
            truth = rng.random()
            y = int(rng.random() < truth)
            for h in (24, 1):
                mid = min(max(truth + bias + rng.gauss(0, 0.05), 0.01), 0.99)
                r = {"ticker": f"{ev}-T{k}", "event_ticker": ev, "close_time": close.isoformat(),
                     "as_of": (close - timedelta(hours=h)).isoformat(), "horizon_h": h,
                     "yes_bid": max(mid - 0.01, 0.0), "yes_ask": min(mid + 0.01, 1.0), "mid": mid, "outcome": y,
                     "strike": k / 10, "period": "dev", "last": min(max(truth + rng.gauss(0, 0.3), 0.01), 0.99),
                     "avg12": min(max(truth + rng.gauss(0, 0.3), 0.01), 0.99),
                     "nowcast": min(max(truth + rng.gauss(0, 0.2), 0.01), 0.99)}
                rows.append(dataset.finish(r))
    return rows


@pytest.fixture()
def led(tmp_path):
    return Ledger(tmp_path / "evolution")


# ---------- ledger ----------

def test_ledger_chain_detects_edits(led):
    led.append("experiments", {"id": "a", "verdict": "rejected"})
    led.append("experiments", {"id": "b", "verdict": "rejected"})
    assert led.verify()["experiments"]["ok"]
    p = led.path("experiments")
    lines = p.read_text(encoding="utf-8").splitlines()
    lines[0] = lines[0].replace("rejected", "beats the market")  # someone "improves" a result
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    v = Ledger(led.root).verify()["experiments"]
    assert not v["ok"] and v["broken_at"] == 1


def test_ledger_deletion_detected_and_append_once(led):
    for i in range(3):
        led.append("mistakes", {"id": str(i)})
    assert led.append_once("mistakes", {"id": "1"}, "id") is None
    p = led.path("mistakes")
    lines = p.read_text(encoding="utf-8").splitlines()
    p.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
    assert not Ledger(led.root).verify()["mistakes"]["ok"]


def test_ledger_backup(led):
    led.append("audit", {"actor": "t", "action": "x"})
    dest = led.backup("b1")
    assert (dest / "audit.jsonl").exists()


# ---------- guard ----------

def test_holdout_rows_refused():
    ok = [{"ticker": "A", "close_time": "2025-08-31T12:00:00+00:00"}]
    guard.assert_no_holdout(ok)
    with pytest.raises(guard.HoldoutViolation):
        guard.assert_no_holdout(ok + [{"ticker": "B", "close_time": "2025-09-01T00:00:00+00:00"}])


def test_forward_rows_must_postdate_freeze():
    guard.assert_frozen_before("2026-12-20T00:00:00+00:00", "2026-12-21T00:00:00+00:00")
    with pytest.raises(guard.HoldoutViolation):
        guard.assert_frozen_before("2026-12-20T00:00:00+00:00", "2026-12-19T00:00:00+00:00")


def test_cycle_lock_yields_to_pipeline(tmp_path):
    pl = tmp_path / ".pipeline.lock"
    pl.write_text("x")
    with pytest.raises(RuntimeError, match="pipeline"):
        with guard.CycleLock(tmp_path / ".evolution.lock", pl):
            pass
    pl.unlink()
    with guard.CycleLock(tmp_path / ".evolution.lock", pl):
        with pytest.raises(RuntimeError, match="another evolution"):
            with guard.CycleLock(tmp_path / ".evolution.lock", pl):
                pass


def test_dev_rows_exclude_holdout_when_data_present():
    if not dataset.SNAPSHOTS.exists():
        pytest.skip("no local CPI archive")
    rows = dataset.dev_rows()
    assert rows and all(not guard.is_holdout(r["close_time"]) for r in rows)


# ---------- scoring ----------

def test_scores_known_values():
    assert scoring.brier([1, 0], [1, 0]) == 0
    assert scoring.brier([0.5, 0.5], [1, 0]) == pytest.approx(0.25)
    assert scoring.log_loss([0.5], [1]) == pytest.approx(np.log(2))
    m = scoring.murphy([0.2, 0.2, 0.8, 0.8], [0, 0, 1, 1])
    assert m["uncertainty"] == pytest.approx(0.25)


def test_multiple_testing_corrections():
    assert scoring.holm([0.01, 0.04, 0.03], 0.05) == [True, False, False]
    assert scoring.holm([0.001, 0.02, 0.04], 0.05) == [True, True, True]
    assert scoring.benjamini_hochberg([0.01, 0.02, 0.9], 0.10) == [True, True, False]


def test_paired_bootstrap_direction():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 400)
    good = np.where(y == 1, 0.8, 0.2)
    bad = np.full(400, 0.5)
    ev = np.repeat(np.arange(40), 10)
    r = scoring.paired_bootstrap(scoring.sq_loss(good, y), scoring.sq_loss(bad, y), ev, 500)
    assert r["diff"] < 0 and r["ci"][1] < 0 and r["p_one_sided"] < 0.01


def test_selective_reports_coverage():
    p = [0.95, 0.9, 0.55, 0.52]
    y = [1, 1, 0, 1]
    s = scoring.selective(p, y, coverages=(1.0, 0.5))
    assert s["points"][1]["coverage"] == 0.5 and s["points"][1]["accuracy"] == 1.0
    assert s["points"][0]["accuracy"] == 0.75


def test_calibration_z():
    z, pv = scoring.poisson_binomial_z([0.5] * 100, [1] * 50 + [0] * 50)
    assert abs(z) < 1e-9 and pv == pytest.approx(1.0)
    assert scoring.poisson_binomial_pmf([0.5, 0.5]).tolist() == pytest.approx([0.25, 0.5, 0.25])
    z, pv = scoring.poisson_binomial_z([0.9] * 100, [1] * 50 + [0] * 50)
    assert z < -10 and pv < 1e-6
    assert scoring.binom_two_sided(5, 10, 0.5) == pytest.approx(1.0)


# ---------- models ----------

def test_pava_is_monotone():
    f = models.pava(np.array([0.1, 0.2, 0.3, 0.4]), np.array([0, 1, 0, 1]))
    out = f(np.array([0.1, 0.2, 0.3, 0.4]))
    assert all(a <= b for a, b in zip(out, out[1:]))


def test_logistic_recovers_slope():
    rng = np.random.default_rng(1)
    x = rng.normal(size=4000)
    y = (rng.random(4000) < models.sigmoid(2 * x - 0.5)).astype(float)
    w, cov = models.fit_logistic(x[:, None], y, prior_var=100)
    assert w[1] == pytest.approx(2, abs=0.2) and w[0] == pytest.approx(-0.5, abs=0.15)
    assert cov.shape == (2, 2)


def test_walk_forward_never_trains_on_the_future():
    rows = synth_rows(18)
    pr = models.walk_forward(models.ZOO["market_platt_v1"], rows, min_train_months=12)
    assert pr and all(p["train_cutoff"] <= p["as_of"] for p in pr)
    first = min(p["month"] for p in pr)
    assert first == sorted({r["month"] for r in rows})[12]


def test_every_zoo_model_predicts_valid_probabilities():
    rows = synth_rows(16)
    for m in models.ZOO.values():
        p, _ = m.predict(m.fit(rows), rows)
        ok = ~np.isnan(p)
        assert ok.any() and np.all((p[ok] >= 0) & (p[ok] <= 1)), m.id


# ---------- champion and challenger ----------

def test_well_calibrated_market_is_not_beaten_by_recalibration(led):
    rows = synth_rows(30, seed=3)
    board = arena.leaderboard(rows, ["market_mid_v1", "market_platt_v1", "market_isotonic_v1", "climatology_v1"])
    res = arena.dev_gate(led, "T1", rows, ["market_platt_v1", "market_isotonic_v1", "climatology_v1"],
                         "market_mid_v1", board, "fp", {}, 300)
    assert all(r["outcome"] == "rejected" for r in res)
    regs = [e for e in led.read("experiments") if e["status"] == "registered"]
    assert len(regs) == 3 and all("success_rule" in e for e in regs)  # registered before results
    assert arena.current_champion(led) == "market_mid_v1"


def test_biased_market_is_beaten_but_only_frozen_not_promoted(led):
    rows = synth_rows(48, seed=4, bias=0.25)  # the quote overstates YES by 25 points: learnable
    board = arena.leaderboard(rows, ["market_mid_v1", "market_platt_v1"])
    res = arena.dev_gate(led, "T1", rows, ["market_platt_v1"], "market_mid_v1", board, "fp", {}, 500)
    assert res[0]["outcome"] == "candidate"
    assert led.latest("models")["kalshi_cpi_brackets/market_platt_v1"]["status"] == "candidate"
    assert arena.current_champion(led) == "market_mid_v1"  # nothing promoted without approval


def test_forward_gate_needs_data_then_requests_approval(led):
    dev = synth_rows(36, seed=5, bias=0.25)
    led.append("models", {"id": "market_platt_v1", "problem": arena.PROBLEM, "status": "candidate",
                          "frozen_at": "2026-12-01T00:00:00+00:00"})
    out = arena.forward_gate(led, "T2", dev, [], "market_mid_v1", 300)
    assert out[0]["state"] == "collecting forward data"
    fwd = synth_rows(12, seed=6, bias=0.25, start=datetime(2027, 1, 12, 12, 25, tzinfo=timezone.utc))
    out = arena.forward_gate(led, "T3", dev, fwd, "market_mid_v1", 500)
    assert out[0]["state"] == "validated: awaiting approval"
    reqs = [r for r in led.latest("approvals").values() if r["type"] == "request"]
    assert reqs and reqs[0]["status"] == "pending"
    assert arena.current_champion(led) == "market_mid_v1"
    arena.promote(led, reqs[0]["id"], "Collin")
    assert arena.current_champion(led) == "market_platt_v1"
    with pytest.raises(ValueError):
        arena.promote(led, reqs[0]["id"], "Collin")  # can't approve twice
    arena.rollback(led, "Collin")
    assert arena.current_champion(led) == "market_mid_v1"
    assert [a["action"] for a in led.read("audit")] == ["promote", "rollback"]


def test_forward_rows_before_freeze_are_not_scored():
    dev = synth_rows(20)
    fwd = synth_rows(3, start=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert arena.forward_preds("market_platt_v1", dev, fwd, "2027-06-01T00:00:00+00:00") == []


def test_decisions_track_coverage_and_fees():
    preds = [{"p": 0.9, "unc": 0.1, "yes_bid": 0.5, "yes_ask": 0.52, "outcome": 1, "event_ticker": "E", "as_of": "1"},
             {"p": 0.5, "unc": 0.1, "yes_bid": 0.49, "yes_ask": 0.51, "outcome": 0, "event_ticker": "E", "as_of": "2"}]
    d = arena.decisions(preds)
    assert d["trades"] == 1 and d["coverage"] == 0.5
    assert d["pnl_per_contract"] == pytest.approx(1 - 0.52 - arena.taker_fee(0.52))


# ---------- mistakes ----------

def test_mistakes_recorded_once_with_required_fields(led):
    rows = synth_rows(16)
    pr = models.walk_forward(models.ZOO["market_mid_v1"], rows)
    for p in pr:
        p["yes_bid"] = p["yes_ask"] = None
    n1 = mistakes.extract(led, pr, "market_mid_v1", "abc", "walk-forward")
    n2 = mistakes.extract(led, pr, "market_mid_v1", "abc", "walk-forward")
    assert n1 > 0 and n2 == 0
    m = led.read("mistakes")[0]
    for k in ("predicted_yes", "outcome", "confidence", "features", "model_id", "model_spec", "conditions_changed",
              "data_flags", "cause", "prevention"):
        assert k in m


def test_pattern_test_separates_signal_from_noise():
    def calibrated_sample(seed):
        rng = random.Random(seed)
        return [{"p": p, "outcome": int(rng.random() < p), "horizon_h": 24, "spread": 0.02}
                for p in [rng.random() for _ in range(600)]]
    # With every forecast truly calibrated, a spurious "pattern" should appear in at most ~q of samples.
    false_alarms = sum(any(t["verdict"].startswith("learnable") for t in mistakes.pattern_test(calibrated_sample(s)))
                       for s in range(60))
    assert false_alarms / 60 <= 0.15
    rng = random.Random(1)
    calibrated = calibrated_sample(1)
    over = [{"p": 0.55, "outcome": int(rng.random() < 0.25), "horizon_h": 1, "spread": 0.02} for _ in range(200)]
    flagged = [t for t in mistakes.pattern_test(calibrated + over) if t["verdict"].startswith("learnable")]
    assert any("50-60" in t["segment"] for t in flagged)


def test_suspect_settlement_is_a_data_issue():
    r = {"p": 0.9, "outcome": 0, "event_ticker": "KXCPI-25OCT", "yes_bid": 0.88, "yes_ask": 0.9, "spread": 0.02}
    assert mistakes.classify(r, {}, None)[0] == "data quality"


# ---------- ideas and knowledge ----------

def test_ideas_at_least_ten_and_no_repeats(led):
    rows = synth_rows(20)
    board = arena.leaderboard(rows, list(models.ZOO))
    led.append("experiments", {"id": "x", "status": "completed", "model_id": "market_platt_v1",
                               "champion": "market_mid_v1", "data_fingerprint": "fp", "data": "dev walk-forward",
                               "verdict": "rejected: no reliable improvement"})
    il = ideas.generate(led, "market_mid_v1", "fp", [], [], board["table"])
    assert len(il) >= 10
    platt = next(i for i in il if i["id"] == "test:market_platt_v1")
    assert not platt["runnable"] and "already tested" in platt["status"]
    assert "market_platt_v1" not in ideas.select(il, 8)


def test_arxiv_parse_and_store(led):
    xml = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2601.00001v1</id>
    <title>Calibrated  forecasts</title><summary>About calibration.</summary><published>2026-01-01T00:00:00Z</published>
    <author><name>A. Author</name></author></entry></feed>"""
    out = knowledge.search_papers(led, 2, 0, http_get=lambda url: xml)
    assert out["new"] == 1 and out["found"] == 2  # second query returns the same paper: stored once

    def down(url):
        raise OSError("offline")
    out = knowledge.search_papers(led, 6, 0, http_get=down)
    assert out["found"] == 0 and any("stopped early" in e for e in out["errors"])
    stats = knowledge.stats(led)
    assert stats["papers_retrieved_unread"] == 1 and stats["papers_summarized"] == 0
    assert knowledge.seed(led) > 0 and knowledge.seed(led) == 0


# ---------- the full cycle ----------

def test_full_cycle_on_synthetic_data(led, tmp_path, monkeypatch):
    rows = synth_rows(30, seed=9)
    monkeypatch.setattr(dataset, "dev_rows", lambda path=None: rows)
    monkeypatch.setattr(dataset, "holdout_events", lambda path=None: set())
    from evolution import history
    payrolls = [dict(r, ticker=r["ticker"].replace("KXCPI", "KXPAYROLLS"),
                     event_ticker=r["event_ticker"].replace("KXCPI", "KXPAYROLLS")) for r in synth_rows(20, seed=3)]
    monkeypatch.setattr(history, "snapshot_rows", lambda series, *a, **k: payrolls if series == "KXPAYROLLS" else [])
    c = cycle._run(led, "manual", True, tmp_path / "missing.db", tmp_path / "missing.csv", export=False)
    assert all(s["ok"] for s in c["steps"]), c["steps"]
    assert len(c["ideas"]) >= 10 and c["dev_results"]
    assert c["report_path"].endswith(".md") and "## 11. Research plan" in open(c["report_path"], encoding="utf-8").read()
    assert led.verify()["cycles"]["ok"]
    c2 = cycle._run(led, "scheduled", True, tmp_path / "missing.db", tmp_path / "missing.csv", export=False)
    assert {e["problem"] for e in c["dev_results"]} == {"kalshi_cpi_brackets", "kalshi_payrolls_brackets"}
    assert set(c["skipped_problems"]) == {"kalshi_core_cpi_brackets", "kalshi_unemployment_brackets",
                                          "kalshi_fed_rate_brackets"}
    pay = c["problems"]["kalshi_payrolls_brackets"]
    assert pay["champion"] == "market_mid_v1" and "nowcast_normal_v1" not in {r["model_id"] for r in pay["leaderboard"]}
    key = lambda e: (e["problem"], e["model_id"])  # noqa: E731
    tested_twice = {key(e) for e in c["dev_results"]} & {key(e) for e in c2["dev_results"]}
    assert not tested_twice  # the same experiment on the same data is not repeated
    assert c2["mistakes"]["new"] == 0
    p = evo_export.payload(led, c2, "report")
    json.dumps(p, default=str)
    assert p["trials_all_time"] == len(c["dev_results"]) + len(c2["dev_results"])
    assert p["ledger_ok"]


def test_next_run_is_sunday_morning():
    nr = cycle.next_run(datetime(2026, 12, 19, 4, 0, tzinfo=timezone.utc))  # Friday night Central
    local = nr.astimezone(cycle.CENTRAL)
    assert local.weekday() == 6 and local.hour == 9


def test_diagnostics_flag_leakage_free_and_secret_patterns():
    fake = "api" + "_key = \"" + "abcdefghijklmnop1234" + "\""  # built at runtime so the scan doesn't flag this file
    assert diagnostics.SECRET_PATTERNS[1].search(fake)
    assert not diagnostics.SECRET_PATTERNS[1].search("api_key = os.environ['X']")
