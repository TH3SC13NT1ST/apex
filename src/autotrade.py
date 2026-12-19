"""Automatic trading on fresh quotes from the continuous recorder: PAPER by default.

Who trades: every model the Evolution Engine has frozen as a candidate (it beat the market on development
data and is now being confirmed on new data). The market-price champion never trades: it IS the price.
Each candidate gets its own $250 paper account, the same size as the real-money cap, so paper results show
what the capped live version would have done.

When: only at the horizons the models were tested on (about 1 hour and about 24 hours before a market
closes), only on quotes less than 5 minutes old, and only when the model's probability beats the price you
would actually pay by at least 3 cents after Kalshi's fee. Sizing and limits go through src/risk.py.

Real money (OFF unless Collin switches it on himself; Claude never does):
    - data/autotrade/live.json must exist with "enabled": true, the exact confirmation sentence below, the
      Kalshi API key id and the path to its private key file (kept outside the repository);
    - the file data/autotrade/STOP must NOT exist (create it to stop all live orders instantly);
    - hard caps, checked again right before every order: $5 per order, $25 of new risk per day, $250 of open
      risk in total, and only the strategies listed in live.json;
    - orders are immediate-or-cancel limit orders at the price that was quoted, so they never rest on the book.
Every paper and live order, accepted or refused, is written to an append-only hash-chained log
(data/autotrade/ledger/orders.jsonl).
"""
from __future__ import annotations

import base64
import json
import math
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data" / "autotrade"
LIVE_CONFIG = DIR / "live.json"
STOP_FILE = DIR / "STOP"
CONFIRMATION = "I understand APEX will place real-money orders on my Kalshi account within these caps."
API = "https://external-api.kalshi.com/trade-api/v2"
ORDER_PATH = "/trade-api/v2/portfolio/events/orders"

PAPER_EQUITY = 250.0
EDGE = 0.03
HORIZON_WINDOWS = {1: (0.5, 1.5), 24: (23.0, 25.0)}  # tested horizon -> hours-to-close window
MAX_QUOTE_AGE = timedelta(minutes=5)


@dataclass(frozen=True)
class Caps:
    per_order: float = 5.0
    per_day: float = 25.0
    total_open: float = 250.0


CAPS = Caps()


def taker_fee(contracts: float, price: float) -> float:
    return math.ceil(0.07 * contracts * price * (1 - price) * 100 - 1e-9) / 100


def horizon_for(hours_to_close: float) -> int | None:
    for h, (lo, hi) in HORIZON_WINDOWS.items():
        if lo <= hours_to_close <= hi:
            return h
    return None


# ---------- strategies: frozen Evolution candidates ----------

class Strategy:
    def __init__(self, problem_id: str, model_id: str, series: str, frozen_at: str, fitted, model):
        self.problem_id, self.model_id, self.series, self.frozen_at = problem_id, model_id, series, frozen_at
        self.fitted, self.model = fitted, model
        self.id = f"{problem_id}/{model_id}"

    def prob_yes(self, row: dict) -> float | None:
        p, _ = self.model.predict(self.fitted, [row])
        v = float(p[0])
        return None if math.isnan(v) else v


def load_strategies(led=None) -> list[Strategy]:
    """Fit every frozen candidate on its problem's development rows, exactly as it was frozen."""
    from evolution import problems
    from evolution.ledger import Ledger
    from evolution.models import ZOO, fit_frozen
    led = led or Ledger()
    out = []
    for key, rec in led.latest("models").items():
        if rec.get("status") != "candidate":
            continue
        pid, mid = (key.split("/", 1) if "/" in key else ("kalshi_cpi_brackets", key))
        prob = problems.PROBLEMS.get(pid)
        if prob is None or mid not in ZOO or any(f not in ("mid",) for f in ZOO[mid].needs):
            continue  # live rows carry market features only; nowcast-based models wait for a live nowcast join
        rows = problems.dev_rows(prob)
        out.append(Strategy(pid, mid, prob.series, rec.get("frozen_at", ""), fit_frozen(ZOO[mid], rows), ZOO[mid]))
    return out


def quote_row(state: dict, now: datetime) -> dict | None:
    """A recorder state as a model input row (same fields as the development snapshots)."""
    from evolution import dataset
    try:
        bid, ask = float(state["yes_bid_dollars"]), float(state["yes_ask_dollars"])
        close = datetime.fromisoformat(state["close"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if ask <= 0 or ask < bid or state.get("status") not in ("active", "open"):
        return None
    h = horizon_for((close - now).total_seconds() / 3600)
    if h is None:
        return None
    return dataset.finish({"ticker": state["ticker"], "event_ticker": state.get("event"), "close_time": close.isoformat(),
                           "as_of": now.isoformat(), "horizon_h": h, "yes_bid": bid, "yes_ask": ask, "mid": (bid + ask) / 2,
                           "outcome": None, "period": "forward", "strike": None, "last": None, "avg12": None,
                           "nowcast": None, "bid_size": float(state.get("yes_bid_size_fp") or 0),
                           "ask_size": float(state.get("yes_ask_size_fp") or 0)})


def decide(p_yes: float, row: dict) -> dict | None:
    """Which side, if any, is cheap enough. Prices include the fee for one contract."""
    yes_cost = row["yes_ask"] + taker_fee(1, row["yes_ask"])
    no_price = 1 - row["yes_bid"]
    no_cost = no_price + taker_fee(1, no_price)
    if p_yes - yes_cost >= EDGE and row["yes_ask"] < 1:
        return {"side": "yes", "price": row["yes_ask"], "cost": yes_cost, "p_win": p_yes, "size": row["ask_size"]}
    if (1 - p_yes) - no_cost >= EDGE and row["yes_bid"] > 0:
        return {"side": "no", "price": no_price, "cost": no_cost, "p_win": 1 - p_yes, "size": row["bid_size"]}
    return None


# ---------- accounts, positions and the order log ----------

class Accounts:
    def __init__(self, led):
        self.led = led

    def open_positions(self, strategy: str | None = None, mode: str | None = None) -> list[dict]:
        settled = {s["order_id"] for s in self.led.read("settlements")}
        return [o for o in self.led.read("orders") if o.get("status") == "filled" and o["id"] not in settled
                and (strategy is None or o["strategy"] == strategy) and (mode is None or o["mode"] == mode)]

    def equity(self, strategy: str) -> float:
        pnl = sum(s["pnl"] for s in self.led.read("settlements") if s["strategy"] == strategy and s["mode"] == "paper")
        return PAPER_EQUITY + pnl

    def spent_today(self, mode: str, now: datetime) -> float:
        day = now.strftime("%Y-%m-%d")
        return sum(o["cost"] for o in self.led.read("orders")
                   if o.get("status") == "filled" and o["mode"] == mode and o["at"][:10] == day)

    def book(self, strategy: str, now: datetime):
        from risk import Book
        pos = self.open_positions(strategy, "paper")
        by_event: dict[str, float] = {}
        for o in pos:
            by_event[o["event"]] = by_event.get(o["event"], 0.0) + o["cost"]
        day = now.strftime("%Y-%m-%d")
        week = (now - timedelta(days=now.weekday())).strftime("%Y-%m-%d")
        sets = [s for s in self.led.read("settlements") if s["strategy"] == strategy and s["mode"] == "paper"]
        return Book(equity=self.equity(strategy), open_risk_by_event=by_event,
                    open_positions={o["ticker"]: {"side": o["side"], "avg_price": o["price"], "mark": o["price"]} for o in pos},
                    pnl_today=sum(s["pnl"] for s in sets if s["at"][:10] == day),
                    pnl_this_week=sum(s["pnl"] for s in sets if s["at"][:10] >= week))


# ---------- live switch and executor ----------

def live_config(path: Path | None = None) -> dict | None:
    """The live settings, or None when live trading is off for any reason."""
    path = path or LIVE_CONFIG
    if STOP_FILE.exists() or not path.exists():
        return None
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    if cfg.get("enabled") is not True or cfg.get("confirmation") != CONFIRMATION:
        return None
    if not cfg.get("key_id") or not cfg.get("private_key_path") or not Path(cfg["private_key_path"]).exists():
        return None
    return cfg


def sign(private_key_pem: bytes, message: str) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa
    key = serialization.load_pem_private_key(private_key_pem, password=None)
    if isinstance(key, ed25519.Ed25519PrivateKey):
        sig = key.sign(message.encode())
    elif isinstance(key, rsa.RSAPrivateKey):
        sig = key.sign(message.encode(), padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
                       hashes.SHA256())
    else:
        raise ValueError("unsupported key type")
    return base64.b64encode(sig).decode()


class LiveExecutor:
    """Sends one immediate-or-cancel limit order. Only constructed when live_config() is not None."""

    def __init__(self, cfg: dict, post=None):
        import requests
        self.cfg, self.post = cfg, post or requests.post
        self.pem = Path(cfg["private_key_path"]).read_bytes()

    def send(self, ticker: str, side: str, contracts: int, price: float, client_id: str) -> dict:
        ts = str(int(time.time() * 1000))
        # V2 orders are on the YES leg: buying NO = selling YES at (1 - NO price).
        body = {"ticker": ticker, "side": "bid" if side == "yes" else "ask", "count": f"{contracts:d}",
                "price": f"{price if side == 'yes' else 1 - price:.4f}", "time_in_force": "immediate_or_cancel",
                "self_trade_prevention_type": "taker_at_cross", "client_order_id": client_id}
        headers = {"KALSHI-ACCESS-KEY": self.cfg["key_id"], "KALSHI-ACCESS-TIMESTAMP": ts,
                   "KALSHI-ACCESS-SIGNATURE": sign(self.pem, ts + "POST" + ORDER_PATH), "Content-Type": "application/json"}
        r = self.post(API.replace("/trade-api/v2", "") + ORDER_PATH, json=body, headers=headers, timeout=15)
        out = {"http": r.status_code}
        try:
            out.update(r.json())
        except ValueError:
            out["text"] = r.text[:300]
        return out


# ---------- the engine ----------

class AutoTrader:
    def __init__(self, led=None, strategies=None, live_post=None, clock=lambda: datetime.now(timezone.utc)):
        from evolution.ledger import Ledger
        self.led = led or Ledger(DIR)
        self.accts = Accounts(self.led)
        self._strategies = strategies
        self._loaded_at = None
        self.live_post = live_post
        self.clock = clock

    def strategies(self) -> list[Strategy]:
        now = self.clock()
        if self._strategies is None or (self._loaded_at and now - self._loaded_at > timedelta(hours=6)):
            self._strategies = load_strategies()
            self._loaded_at = now
        return self._strategies

    def _log(self, rec: dict) -> dict:
        return self.led.append("orders", rec)

    def on_quotes(self, states: dict[str, dict], quote_time: datetime) -> list[dict]:
        """Called by the recorder after every pass with ticker -> latest state (plus series/event/close)."""
        now = self.clock()
        if now - quote_time > MAX_QUOTE_AGE:
            return []
        done = []
        held = {(o["strategy"], o["ticker"]) for o in self.accts.open_positions()}
        for s in self.strategies():
            for t, st in states.items():
                if st.get("series") != s.series or (s.id, t) in held:
                    continue
                row = quote_row({**st, "ticker": t}, now)
                if row is None:
                    continue
                p = s.prob_yes(row)
                d = decide(p, row) if p is not None else None
                if d is None:
                    continue
                done.append(self._paper(s, row, d, p, quote_time, now))
                live = self._live(s, row, d, p, now)
                if live:
                    done.append(live)
        return done

    def _paper(self, s, row, d, p, quote_time, now) -> dict:
        from risk import Proposal, check
        book = self.accts.book(s.id, now)
        n = max(0, min(int(CAPS.per_order // d["cost"]), int(d["size"])))
        rec = {"id": f"paper:{s.id}:{row['ticker']}:{now:%Y%m%dT%H%M%S}", "mode": "paper", "strategy": s.id,
               "ticker": row["ticker"], "event": row["event_ticker"], "side": d["side"], "contracts": n,
               "price": d["price"], "fee": taker_fee(n, d["price"]) if n else 0.0, "p_yes_model": p,
               "market_mid": row["mid"], "horizon_h": row["horizon_h"], "at": now.isoformat(timespec="seconds"),
               "quote_time": quote_time.isoformat(timespec="seconds")}
        rec["cost"] = round(n * d["price"] + rec["fee"], 4)
        why = [] if n else ["no size available at the quoted price"]
        if n:
            why = check(Proposal(row["ticker"], row["event_ticker"], d["side"], n, rec["cost"] / n, quote_time,
                                 f"frozen candidate {s.id}", d["p_win"]), book, now)
        rec.update(status="filled" if not why else "refused", reasons=why)
        return self._log(rec)

    def _live(self, s, row, d, p, now) -> dict | None:
        cfg = live_config()
        if cfg is None or s.id not in cfg.get("strategies", []):
            return None
        n = int(min(CAPS.per_order, cfg.get("per_order", CAPS.per_order)) // d["cost"])
        n = max(0, min(n, int(d["size"])))
        cost = round(n * d["price"] + (taker_fee(n, d["price"]) if n else 0), 4)
        open_risk = sum(o["cost"] for o in self.accts.open_positions(mode="live"))
        why = []
        if n == 0:
            why.append("order too small for the per-order cap")
        if self.accts.spent_today("live", now) + cost > min(CAPS.per_day, cfg.get("per_day", CAPS.per_day)):
            why.append("daily live cap reached")
        if open_risk + cost > min(CAPS.total_open, cfg.get("total_open", CAPS.total_open)):
            why.append("total live cap reached")
        if STOP_FILE.exists():
            why.append("STOP file present")
        rec = {"id": f"live:{s.id}:{row['ticker']}:{now:%Y%m%dT%H%M%S}", "mode": "live", "strategy": s.id,
               "ticker": row["ticker"], "event": row["event_ticker"], "side": d["side"], "contracts": n,
               "price": d["price"], "cost": cost, "p_yes_model": p, "at": now.isoformat(timespec="seconds")}
        if why:
            return self._log({**rec, "status": "refused", "reasons": why})
        client_id = f"apex-{uuid.uuid4().hex[:20]}"
        resp = LiveExecutor(cfg, self.live_post).send(row["ticker"], d["side"], n, d["price"], client_id)
        filled = float(resp.get("fill_count") or 0)
        status = "filled" if resp.get("http") == 201 and filled > 0 else "not filled"
        fill_price = float(resp["average_fill_price"]) if resp.get("average_fill_price") else d["price"]
        if d["side"] == "no" and resp.get("average_fill_price"):
            fill_price = 1 - fill_price
        fee = float(resp.get("average_fee_paid") or 0) * filled
        return self._log({**rec, "status": status, "client_order_id": client_id, "response": resp,
                          "contracts": filled if filled else n, "price": fill_price,
                          "cost": round(filled * fill_price + fee, 4) if filled else 0.0})

    def settle(self, results: dict[str, str]) -> list[dict]:
        """results: ticker -> 'yes' / 'no' for markets that have settled."""
        out = []
        now = self.clock()
        for o in self.accts.open_positions():
            r = results.get(o["ticker"])
            if r not in ("yes", "no"):
                continue
            payout = float(o["contracts"]) if r == o["side"] else 0.0
            out.append(self.led.append("settlements", {"id": f"settle:{o['id']}", "order_id": o["id"], "mode": o["mode"],
                                                        "strategy": o["strategy"], "ticker": o["ticker"], "result": r,
                                                        "payout": payout, "pnl": round(payout - o["cost"], 4),
                                                        "at": now.isoformat(timespec="seconds")}))
        return out


def summary(led=None) -> dict:
    """For the dashboard: per strategy and mode, trades, open risk, settled P&L."""
    from evolution.ledger import Ledger
    led = led or Ledger(DIR)
    orders, sets = led.read("orders"), led.read("settlements")
    out = {}
    for o in orders:
        k = f"{o['mode']}:{o['strategy']}"
        e = out.setdefault(k, {"mode": o["mode"], "strategy": o["strategy"], "filled": 0, "refused": 0, "open_risk": 0.0,
                               "settled": 0, "pnl": 0.0, "wins": 0})
        e["filled" if o.get("status") == "filled" else "refused"] += 1
    settled_ids = {s["order_id"] for s in sets}
    for o in orders:
        if o.get("status") == "filled" and o["id"] not in settled_ids:
            out[f"{o['mode']}:{o['strategy']}"]["open_risk"] += o["cost"]
    for s in sets:
        e = out.get(f"{s['mode']}:{s['strategy']}")
        if e:
            e["settled"] += 1
            e["pnl"] += s["pnl"]
            e["wins"] += s["pnl"] > 0
    return {"strategies": list(out.values()), "live_enabled": live_config() is not None,
            "stop_file": STOP_FILE.exists(), "caps": CAPS.__dict__, "recent": orders[-50:][::-1]}


def setup() -> int:
    """Interactive, run by Collin himself: writes data/autotrade/live.json. Never prints the key."""
    print("APEX real-money setup. Caps: $5 per order, $25 of new risk per day, $250 open in total.")
    print("Nothing trades live until you list a strategy and the STOP file is absent.\n")
    key_id = input("Kalshi API key ID (the ID, not the private key): ").strip()
    pem = input("Full path to the private key file (keep it outside the apex folder): ").strip().strip('"')
    if not Path(pem).exists():
        print("That file does not exist. Nothing was written.")
        return 1
    if str(Path(pem).resolve()).lower().startswith(str(ROOT.resolve()).lower()):
        print("The key file is inside the APEX folder, which is a public repository. Move it elsewhere first.")
        return 1
    DIR.mkdir(parents=True, exist_ok=True)
    cfg = {"enabled": False, "confirmation": "", "key_id": key_id, "private_key_path": pem, "strategies": [],
           "per_order": CAPS.per_order, "per_day": CAPS.per_day, "total_open": CAPS.total_open,
           "written_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    LIVE_CONFIG.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    print(f"\nSaved the key ID and file location to {LIVE_CONFIG}. Live trading is OFF (disarmed).")
    print("Next: test the key (read-only):   .venv\\Scripts\\python src\\autotrade.py check")
    print("Arming is a separate step, later:  .venv\\Scripts\\python src\\autotrade.py arm")
    return 0


def arm() -> int:
    """Run by Collin himself: switch live trading on (still no strategy trades until listed)."""
    if not LIVE_CONFIG.exists():
        print("Run setup first.")
        return 1
    cfg = json.loads(LIVE_CONFIG.read_text(encoding="utf-8"))
    print(f"Caps: ${cfg['per_order']} per order, ${cfg['per_day']} new risk per day, ${cfg['total_open']} open in total.")
    print(f"To arm live trading, type this sentence exactly (or press Enter to cancel):\n  {CONFIRMATION}")
    try:
        typed = input("> ").strip()
    except (KeyboardInterrupt, EOFError):
        typed = ""
    if typed != CONFIRMATION:
        print("Not armed. Nothing changed.")
        return 1
    cfg.update(enabled=True, confirmation=typed, armed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    LIVE_CONFIG.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    print(f"Armed. Live strategies: {cfg['strategies'] or 'none (nothing will trade until you add one)'}.")
    print(f"Disarm any time:  .venv\\Scripts\\python src\\autotrade.py disarm   (or create {STOP_FILE})")
    return 0


def disarm() -> int:
    if LIVE_CONFIG.exists():
        cfg = json.loads(LIVE_CONFIG.read_text(encoding="utf-8"))
        cfg.update(enabled=False, confirmation="")
        LIVE_CONFIG.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    print("Live trading is OFF.")
    return 0


def check(get=None) -> int:
    """Read-only test of the key: signs GET /portfolio/balance. Places no order."""
    import requests
    path = LIVE_CONFIG
    if not path.exists():
        print("No live.json yet: run  python src/autotrade.py setup")
        return 1
    cfg = json.loads(path.read_text(encoding="utf-8"))
    pem = Path(cfg.get("private_key_path", ""))
    if not pem.exists():
        print("The private key file in live.json was not found.")
        return 1
    ts = str(int(time.time() * 1000))
    bal = "/trade-api/v2/portfolio/balance"
    headers = {"KALSHI-ACCESS-KEY": cfg["key_id"], "KALSHI-ACCESS-TIMESTAMP": ts,
               "KALSHI-ACCESS-SIGNATURE": sign(pem.read_bytes(), ts + "GET" + bal)}
    r = (get or requests.get)(API.replace("/trade-api/v2", "") + bal, headers=headers, timeout=15)
    if r.status_code != 200:
        print(f"Kalshi refused the key (HTTP {r.status_code}): {r.text[:200]}")
        return 1
    print(f"Key works. Balance response: {r.json()}")
    print(f"Live trading is {'ON' if live_config() else 'OFF'}; live strategies: {cfg.get('strategies') or 'none'}.")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "summary"
    if cmd == "setup":
        sys.exit(setup())
    if cmd == "check":
        sys.exit(check())
    if cmd == "arm":
        sys.exit(arm())
    if cmd == "disarm":
        sys.exit(disarm())
    print(json.dumps(summary(), indent=1, default=str))
    sys.exit(0)
