"""Automatic trading: paper by default, live only with Collin's own switch, hard caps, kill switch."""

import base64
import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

import autotrade
from evolution.ledger import Ledger

NOW = datetime(2027, 1, 8, 12, 30, tzinfo=timezone.utc)


class FakeModel:
    needs = ()

    def __init__(self, p):
        self.p = p

    def predict(self, fitted, rows):
        return np.array([self.p] * len(rows)), np.zeros(len(rows))


def strat(p=0.70):
    return autotrade.Strategy("kalshi_payrolls_brackets", "fake_v1", "KXPAYROLLS", "2026-12-19T00:00:00+00:00", None, FakeModel(p))


def state(bid=0.50, ask=0.52, hours=1.0, size="500"):
    close = (NOW + timedelta(hours=hours)).isoformat().replace("+00:00", "Z")
    return {"series": "KXPAYROLLS", "event": "KXPAYROLLS-27JAN", "close": close, "status": "active",
            "yes_bid_dollars": f"{bid:.4f}", "yes_ask_dollars": f"{ask:.4f}", "yes_bid_size_fp": size, "yes_ask_size_fp": size}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(autotrade, "DIR", tmp_path)
    monkeypatch.setattr(autotrade, "LIVE_CONFIG", tmp_path / "live.json")
    monkeypatch.setattr(autotrade, "STOP_FILE", tmp_path / "STOP")
    return tmp_path


def trader(env, p=0.70, post=None):
    return autotrade.AutoTrader(Ledger(env), strategies=[strat(p)], live_post=post, clock=lambda: NOW)


def test_horizons_and_decisions():
    assert autotrade.horizon_for(1.2) == 1 and autotrade.horizon_for(24.5) == 24 and autotrade.horizon_for(5) is None
    row = {"yes_bid": 0.50, "yes_ask": 0.52, "ask_size": 10, "bid_size": 10}
    assert autotrade.decide(0.70, row)["side"] == "yes"
    assert autotrade.decide(0.30, row)["side"] == "no"
    assert autotrade.decide(0.53, row) is None  # edge after the fee is under 3 cents


def test_paper_trade_capped_and_not_repeated(env):
    t = trader(env)
    out = t.on_quotes({"KXPAYROLLS-27JAN-T100": state()}, NOW)
    assert len(out) == 1 and out[0]["mode"] == "paper" and out[0]["status"] == "filled"
    assert out[0]["cost"] <= autotrade.CAPS.per_order and out[0]["side"] == "yes"
    assert t.on_quotes({"KXPAYROLLS-27JAN-T100": state()}, NOW) == []  # already holding it
    s = t.settle({"KXPAYROLLS-27JAN-T100": "yes"})
    assert s[0]["pnl"] > 0
    assert autotrade.summary(Ledger(env))["strategies"][0]["settled"] == 1


def test_stale_quotes_and_untested_horizons_ignored(env):
    t = trader(env)
    assert t.on_quotes({"A": state()}, NOW - timedelta(minutes=10)) == []
    assert t.on_quotes({"A": state(hours=6)}, NOW) == []


def test_live_is_off_without_collins_switch(env):
    calls = []
    t = trader(env, post=lambda *a, **k: calls.append(1))
    t.on_quotes({"KXPAYROLLS-27JAN-T100": state()}, NOW)
    assert not calls and autotrade.live_config() is None
    (env / "live.json").write_text(json.dumps({"enabled": True, "confirmation": "yes", "key_id": "k",
                                               "private_key_path": str(env / "nokey.pem")}))
    assert autotrade.live_config() is None  # wrong sentence, missing key file


def make_live(env, strategies=("kalshi_payrolls_brackets/fake_v1",)):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    key = ed25519.Ed25519PrivateKey.generate()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    (env / "test.pem").write_bytes(pem)
    (env / "live.json").write_text(json.dumps({"enabled": True, "confirmation": autotrade.CONFIRMATION, "key_id": "test-key",
                                               "private_key_path": str(env / "test.pem"), "strategies": list(strategies)}))
    return key


class Resp:
    status_code = 201

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


def test_live_order_signed_capped_and_stoppable(env):
    key = make_live(env)
    sent = []

    def post(url, json=None, headers=None, timeout=None):
        sent.append((url, json, headers))
        return Resp({"order_id": "o1", "fill_count": json["count"], "remaining_count": "0", "average_fill_price": json["price"],
                     "average_fee_paid": "0.0100", "ts_ms": 1})
    t = trader(env, p=0.30, post=post)
    out = t.on_quotes({"KXPAYROLLS-27JAN-T100": state()}, NOW)
    live = [o for o in out if o["mode"] == "live"][0]
    url, body, headers = sent[0]
    assert url.endswith("/trade-api/v2/portfolio/events/orders")
    assert body["side"] == "ask" and body["price"] == "0.5000" and body["time_in_force"] == "immediate_or_cancel"
    msg = (headers["KALSHI-ACCESS-TIMESTAMP"] + "POST/trade-api/v2/portfolio/events/orders").encode()
    key.public_key().verify(base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]), msg)  # raises if wrong
    assert live["status"] == "filled" and live["cost"] <= autotrade.CAPS.per_order + 0.5
    # daily cap: keep offering new markets until refused
    refused = []
    for i in range(20):
        r = t.on_quotes({f"KXPAYROLLS-27JAN-T{200 + i}": state()}, NOW)
        refused += [o for o in r if o["mode"] == "live" and o["status"] == "refused"]
    assert refused and "daily live cap reached" in refused[0]["reasons"]
    spent = sum(o["cost"] for o in Ledger(env).read("orders") if o["mode"] == "live" and o["status"] == "filled")
    assert spent <= autotrade.CAPS.per_day
    (env / "STOP").write_text("stop")
    n = len(sent)
    trader(env, p=0.30, post=post).on_quotes({"KXPAYROLLS-27FEB-T100": state()}, NOW)
    assert len(sent) == n  # kill switch: no request at all


def test_live_only_for_listed_strategies(env):
    make_live(env, strategies=["some_other/strategy"])
    sent = []
    trader(env, p=0.30, post=lambda *a, **k: sent.append(1)).on_quotes({"KXPAYROLLS-27JAN-T100": state()}, NOW)
    assert not sent


def test_setup_saves_disarmed_and_arm_is_separate(env, monkeypatch, tmp_path_factory):
    keydir = tmp_path_factory.mktemp("outside")
    (keydir / "k.key").write_text("not read by setup")
    answers = iter(["key-id-123", str(keydir / "k.key")])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert autotrade.setup() == 0
    cfg = json.loads((env / "live.json").read_text())
    assert cfg["enabled"] is False and cfg["key_id"] == "key-id-123" and cfg["strategies"] == []
    assert autotrade.live_config() is None
    monkeypatch.setattr("builtins.input", lambda prompt="": "")
    assert autotrade.arm() == 1 and json.loads((env / "live.json").read_text())["enabled"] is False
    monkeypatch.setattr("builtins.input", lambda prompt="": autotrade.CONFIRMATION)
    assert autotrade.arm() == 0 and json.loads((env / "live.json").read_text())["enabled"] is True
    assert autotrade.disarm() == 0 and json.loads((env / "live.json").read_text())["enabled"] is False
