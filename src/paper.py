"""Forward paper trading: hypothetical trades on prices we actually recorded. No orders, ever.

Rules that keep this honest:
- A Kalshi strategy may only act on a FRESH snapshot (the risk check rejects quotes older than
  5 minutes), so trades can't be back-filled from old files with hindsight.
- Strategies are frozen and versioned. Changing a rule means a new strategy id, and the old
  record stays as it is.
- Every Kalshi proposal goes through risk.check (2% per position, 10% per event, loss stops,
  no averaging down, positive expected value after fees).
- You buy YES at the recorded ask and NO at (1 - recorded YES bid), plus Kalshi's taker fee,
  and no more contracts than the order book showed at that price.
- Open positions are marked at the price you could SELL at now (YES bid, or 1 - YES ask for NO).
- Positions are held to settlement; a settled contract pays $1 or $0.

ETF strategies (trend 12m and a SPY benchmark) start with $10,000 on their first run and
rebalance after each month end, at the first close after the signal, paying 10 bp of every
dollar traded. Values use dividend-adjusted closes, so returns include dividends.
"""

import math
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pandas as pd

from backtest import COST as ETF_COST, LOOKBACK
from baseline import prob_above, strike_from_ticker
from fetch_etfs import CASH, UNIVERSE
from risk import Book, Proposal, check
from store import notify, rows

START_EQUITY = 10_000.0
MAX_HOURS_TO_CLOSE = 48  # the history tests used prices 1h and 24h before close; stay in that range
MARGIN = 0.05


@dataclass(frozen=True)
class StrategyInfo:
    id: str
    name: str
    kind: str  # 'kalshi' or 'etf'
    status: str  # 'active hypothesis', 'retired hypothesis (tracked forward)', 'benchmark'
    hypothesis: str
    evidence: str


STRATEGIES = {
    "kalshi_calibrated_fade_v1": StrategyInfo(
        "kalshi_calibrated_fade_v1", "Calibrated longshot fade (CPI)", "kalshi", "active hypothesis",
        "Contracts priced 5-20% YES on Kalshi CPI resolve YES less often than priced (favorite-longshot "
        "bias). Buy NO when the history-based probability says NO is cheap after fees.",
        "Historical test (dev months, 1 contract per trade): win rate 87-93%, about 0 cents per contract, "
        "95% CI roughly -9 to +6. No evidence of an edge yet; tracked forward to collect independent data."),
    "cpi_nowcast_disagreement_v1": StrategyInfo(
        "cpi_nowcast_disagreement_v1", "Cleveland Fed nowcast disagreement (CPI)", "kalshi",
        "retired hypothesis (tracked forward)",
        "When the Cleveland Fed nowcast implies a bracket probability more than 5 cents better than "
        "the Kalshi price after fees, buy that side.",
        "G3 NO-GO: on development months the nowcast's Brier score was worse than Kalshi's and its trades "
        "lost about 2 cents per contract (CI includes zero). Kept running on paper only as a control."),
    "etf_trend_12m_v1": StrategyInfo(
        "etf_trend_12m_v1", "ETF 12-month trend following", "etf", "active hypothesis",
        "Hold each of 8 asset-class ETFs only while its 12-month return beats cash (SHY); otherwise hold SHY.",
        "Backtest Mar 2007 - Nov 2026: CAGR 4.8%, Sharpe 0.49, max drawdown -10.2% vs SPY 10.7% / 0.61 / "
        "-50.8%. Sharpe differences vs benchmarks are not significant. A risk-control tool, not a return booster."),
    "etf_spy_hold_v1": StrategyInfo(
        "etf_spy_hold_v1", "SPY buy and hold (benchmark)", "etf", "benchmark",
        "Benchmark: 100% S&P 500 ETF, never rebalanced.", "Benchmark for every forward strategy."),
}


# ---------- fees and prices ----------

def order_fee(contracts: float, price: float) -> float:
    """Kalshi taker fee for one order: round_up(0.07 * C * P * (1 - P)) to the cent."""
    return math.ceil(round(0.07 * contracts * price * (1 - price) * 100, 6)) / 100


def buy_price(snap: dict, side: str) -> float | None:
    p = snap["yes_ask"] if side == "yes" else (1 - snap["yes_bid"] if snap["yes_bid"] is not None else None)
    return p if p is not None and 0 < p < 1 else None


def mark_price(snap: dict, side: str) -> float:
    """What you could sell the position for right now."""
    if side == "yes":
        return snap["yes_bid"] or 0.0
    return 1 - snap["yes_ask"] if snap["yes_ask"] else 0.0


def available_size(snap: dict, side: str) -> float:
    """Contracts shown at the price we'd pay. Buying NO lifts the YES bid."""
    size = snap["yes_ask_size"] if side == "yes" else snap["yes_bid_size"]
    return size if size is not None else 0.0


# ---------- models used by the Kalshi strategies ----------

def calibration_model(dev_rows: list[dict], prior_weight: float = 20.0, n_bins: int = 20):
    """P(YES) given a price, from how often contracts at that price resolved YES in the dev months.

    Bins of 5 cents. Each bin is shrunk toward its own average price with `prior_weight` pseudo
    observations, so a bin with few markets can't produce an extreme estimate.
    """
    bins = [[0, 0.0, 0] for _ in range(n_bins)]  # hits, sum of prices, n
    for r in dev_rows:
        i = min(int(r["mid"] * n_bins), n_bins - 1)
        bins[i][0] += r["outcome"]
        bins[i][1] += r["mid"]
        bins[i][2] += 1

    def p_yes(price: float) -> float:
        i = min(int(price * n_bins), n_bins - 1)
        hits, psum, n = bins[i]
        center = psum / n if n else price
        return (hits + prior_weight * center) / (n + prior_weight)

    return p_yes


# ---------- book keeping ----------

def open_trades(con: sqlite3.Connection, strategy: str) -> list[dict]:
    return rows(con, "SELECT * FROM paper_trades WHERE strategy = ? AND exit_at IS NULL", (strategy,))


def realized_pnl(t: dict) -> float:
    return t["quantity"] * (t["exit_price"] - t["entry_price"]) - t["entry_fee"] - (t["exit_fee"] or 0)


def latest_snapshots(con: sqlite3.Connection, at: str | None = None) -> dict[str, dict]:
    """The newest snapshot of every ticker, as of `at` (default: now)."""
    q = """SELECT s.*, m.event_ticker, m.series, m.close_time, m.floor_strike, m.strike_type, m.title, m.subtitle
           FROM market_snapshots s JOIN markets m USING (ticker)
           WHERE s.recorded_at = (SELECT MAX(recorded_at) FROM market_snapshots s2
                                  WHERE s2.ticker = s.ticker {cond})"""
    if at:
        return {r["ticker"]: r for r in rows(con, q.format(cond="AND s2.recorded_at <= ?"), (at,))}
    return {r["ticker"]: r for r in rows(con, q.format(cond=""))}


def kalshi_book(con: sqlite3.Connection, strategy: str, snaps: dict[str, dict], now: datetime) -> Book:
    all_trades = rows(con, "SELECT * FROM paper_trades WHERE strategy = ?", (strategy,))
    realized = sum(realized_pnl(t) for t in all_trades if t["exit_at"])
    open_ = [t for t in all_trades if not t["exit_at"]]
    risk_by_event, positions, unreal = {}, {}, 0.0
    for t in open_:
        cost = t["quantity"] * t["entry_price"] + t["entry_fee"]
        risk_by_event[t["event_ticker"]] = risk_by_event.get(t["event_ticker"], 0) + cost
        snap = snaps.get(t["ticker"])
        mark = mark_price(snap, t["side"]) if snap else t["entry_price"]
        unreal += t["quantity"] * (mark - t["entry_price"]) - t["entry_fee"]
        positions[t["ticker"]] = {"side": t["side"], "avg_price": t["entry_price"], "mark": mark}

    def pnl_since(cutoff: datetime) -> float:
        c = cutoff.isoformat()
        closed = sum(realized_pnl(t) for t in all_trades if t["exit_at"] and t["exit_at"] >= c)
        return closed  # realized losses since the cutoff; open marks are added below

    equity = START_EQUITY + realized + unreal
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return Book(equity=equity, open_risk_by_event=risk_by_event, open_positions=positions,
                pnl_today=pnl_since(day_start) + min(unreal, 0),
                pnl_this_week=pnl_since(day_start - timedelta(days=day_start.weekday())) + min(unreal, 0))


# ---------- Kalshi strategies ----------

def decide_fade(snap: dict, p_yes_model) -> tuple[str, float, str] | None:
    if snap["series"] not in ("KXCPI", "KXCPICORE") or snap["yes_bid"] is None or snap["yes_ask"] is None:
        return None
    mid = (snap["yes_bid"] + snap["yes_ask"]) / 2
    if not 0.05 <= mid <= 0.20:
        return None
    cost = buy_price(snap, "no")
    if cost is None:
        return None
    p_no = 1 - p_yes_model(mid)
    edge = p_no - cost - order_fee(1, cost)
    if edge <= 0:
        return None
    why = (f"YES mid {mid:.2f} is in the 5-20% longshot band. In dev-month history, contracts at this price "
           f"resolved YES {1 - p_no:.1%} of the time (shrunk estimate), so NO is worth {p_no:.2f} vs a cost of "
           f"{cost:.2f} + fee: edge {edge * 100:+.1f} c/contract before uncertainty.")
    return "no", p_no, why


def decide_nowcast(snap: dict, nowcast: float | None, sigma: float) -> tuple[str, float, str] | None:
    if snap["series"] != "KXCPI" or nowcast is None or snap["strike_type"] != "greater":
        return None
    p_yes = prob_above(strike_from_ticker(snap["ticker"]), nowcast, sigma)
    for side, p in (("yes", p_yes), ("no", 1 - p_yes)):
        cost = buy_price(snap, side)
        if cost is None:
            continue
        edge = p - cost - order_fee(1, cost)
        if edge > MARGIN:
            why = (f"Cleveland Fed nowcast {nowcast:+.2f}% m/m (sigma {sigma:.2f}) gives P(above "
                   f"{strike_from_ticker(snap['ticker'])}) = {p_yes:.2f}. Buying {side.upper()} at {cost:.2f} has "
                   f"edge {edge * 100:+.1f} c after fees, above the 5 c margin. Retired hypothesis: control only.")
            return side, p, why
    return None


def run_kalshi(con: sqlite3.Connection, now: datetime, p_yes_model, nowcast_for, sigma: float) -> list[dict]:
    """Propose and record trades for both Kalshi strategies on the freshest snapshot."""
    snaps = latest_snapshots(con)
    made = []
    for strategy in ("kalshi_calibrated_fade_v1", "cpi_nowcast_disagreement_v1"):
        book = kalshi_book(con, strategy, snaps, now)
        held = {t["ticker"] for t in open_trades(con, strategy)}
        for snap in sorted(snaps.values(), key=lambda s: s["ticker"]):
            close = datetime.fromisoformat(snap["close_time"].replace("Z", "+00:00"))
            quote_time = datetime.fromisoformat(snap["recorded_at"])
            if not timedelta(0) < close - quote_time <= timedelta(hours=MAX_HOURS_TO_CLOSE):
                continue
            if snap["ticker"] in held:
                continue  # one position per contract: no adding, no averaging
            if strategy == "kalshi_calibrated_fade_v1":
                d = decide_fade(snap, p_yes_model)
            else:
                d = decide_nowcast(snap, nowcast_for(snap["event_ticker"]), sigma)
            if d is None:
                continue
            side, p, why = d
            price = buy_price(snap, side)
            per_contract = price + order_fee(1, price)
            contracts = math.floor(min(0.02 * book.equity / per_contract, available_size(snap, side)))
            if contracts < 1:
                continue
            fee = order_fee(contracts, price)
            prop = Proposal(ticker=snap["ticker"], event=snap["event_ticker"], side=side, contracts=contracts,
                            price=price + fee / contracts, quote_time=quote_time, hypothesis=why, est_prob=p)
            reasons = check(prop, book, now)
            if reasons:
                continue
            con.execute(
                """INSERT OR IGNORE INTO paper_trades (strategy, ticker, event_ticker, side, quantity, entry_price,
                   entry_fee, decided_at, logged_at, est_prob, reasoning) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (strategy, snap["ticker"], snap["event_ticker"], side, contracts, price, fee, snap["recorded_at"],
                 now.isoformat(), p, why))
            book.open_risk_by_event[snap["event_ticker"]] = book.open_risk_by_event.get(snap["event_ticker"], 0) \
                + contracts * price + fee
            held.add(snap["ticker"])
            made.append({"strategy": strategy, "ticker": snap["ticker"], "side": side, "contracts": contracts})
    return made


def settle_kalshi(con: sqlite3.Connection) -> int:
    """Close open Kalshi paper positions whose market has settled."""
    n = 0
    for t in rows(con, """SELECT p.trade_id, p.side, m.result, m.close_time FROM paper_trades p
                          JOIN markets m USING (ticker)
                          WHERE p.exit_at IS NULL AND m.result IN ('yes','no')"""):
        won = (t["result"] == t["side"])
        con.execute("UPDATE paper_trades SET exit_price=?, exit_fee=0, exit_at=?, exit_reason=? WHERE trade_id=?",
                    (1.0 if won else 0.0, t["close_time"].replace("Z", "+00:00"), f"settled {t['result'].upper()}",
                     t["trade_id"]))
        n += 1
    return n


# ---------- ETF strategies ----------

def etf_prices(con: sqlite3.Connection) -> pd.DataFrame:
    df = pd.DataFrame(rows(con, "SELECT date, symbol, close FROM etf_prices"))
    if df.empty:
        return df
    return df.pivot(index="date", columns="symbol", values="close").sort_index().rename(index=pd.Timestamp)


def trend_targets(daily: pd.DataFrame, as_of: pd.Timestamp) -> tuple[pd.Timestamp, dict, dict]:
    """Trend weights decided at the last COMPLETE month end before `as_of`, plus each 12m return."""
    cols = list(UNIVERSE) + [CASH]
    d = daily.loc[:as_of, cols].dropna()
    monthly = d.resample("ME").last()
    # The month containing as_of isn't finished (or is finishing today): use the one before it.
    if monthly.index[-1].to_period("M") == as_of.to_period("M"):
        monthly = monthly.iloc[:-1]
    past = (monthly / monthly.shift(LOOKBACK) - 1).iloc[-1]
    risky = list(UNIVERSE)
    on = [s for s in risky if past[s] > past[CASH]]
    w = {s: 1 / len(risky) for s in on}
    w[CASH] = 1 - sum(w.values())
    return monthly.index[-1], {k: v for k, v in w.items() if v > 1e-12}, past.to_dict()


def etf_value(t: dict, daily: pd.DataFrame, on: pd.Timestamp) -> float:
    """Value of a lot on `on`, from today's adjusted series (so dividends are included)."""
    entry_day = pd.Timestamp(t["decided_at"][:10])
    a = daily[t["ticker"]]
    return t["quantity"] * t["entry_price"] * float(a.loc[:on].iloc[-1]) / float(a.loc[:entry_day].iloc[-1])


def etf_reason(sym: str, w: float, month: pd.Timestamp, past: dict) -> str:
    cash_ret = past[CASH]
    if sym == CASH:
        off = [s for s in UNIVERSE if past[s] <= cash_ret]
        return (f"{len(off)} of {len(UNIVERSE)} ETFs ({', '.join(off) or 'none'}) did not beat cash over the 12 months "
                f"to {month:%b %Y} (SHY {cash_ret:+.1%}), so their {w:.1%} sits in SHY.")
    return (f"{sym} returned {past[sym]:+.1%} over the 12 months to {month:%b %Y}, beating cash (SHY {cash_ret:+.1%}), "
            f"so it gets an equal slice: {w:.1%}.")


def run_etf(con: sqlite3.Connection, now: datetime) -> list[dict]:
    daily = etf_prices(con)
    if daily.empty:
        return []
    last_day = daily.index[-1]
    day = last_day.strftime("%Y-%m-%d") + "T21:00:00+00:00"  # US market close, roughly, in UTC
    made = []
    for strategy in ("etf_trend_12m_v1", "etf_spy_hold_v1"):
        trades = rows(con, "SELECT * FROM paper_trades WHERE strategy = ?", (strategy,))
        open_ = [t for t in trades if not t["exit_at"]]
        if strategy == "etf_spy_hold_v1":
            if trades:
                continue
            month, targets, past = None, {"SPY": 1.0}, {}
        else:
            month, targets, past = trend_targets(daily, last_day)
            if open_:
                last_decision = pd.Timestamp(max(t["decided_at"] for t in trades)[:10])
                if last_decision.to_period("M") > month.to_period("M"):
                    continue  # already traded on this signal
        values = {t["trade_id"]: etf_value(t, daily, last_day) for t in open_}
        equity = (START_EQUITY + sum(realized_pnl(t) for t in trades if t["exit_at"])
                  + sum(values[t["trade_id"]] - t["quantity"] * t["entry_price"] - t["entry_fee"] for t in open_))
        current: dict[str, float] = {}
        for t in open_:
            current[t["ticker"]] = current.get(t["ticker"], 0.0) + values[t["trade_id"]]
            con.execute("UPDATE paper_trades SET exit_price=?, exit_fee=0, exit_at=?, exit_reason=? WHERE trade_id=?",
                        (values[t["trade_id"]] / t["quantity"], day, "monthly rebalance", t["trade_id"]))
        # Pay 10 bp on the dollars that actually change hands, and keep the fees inside the equity.
        fees = {s: ETF_COST * abs(equity * w - current.get(s, 0.0)) for s, w in targets.items()}
        for s in current:
            if s not in targets:
                fees.setdefault("_sold", 0.0)
                fees["_sold"] += ETF_COST * current[s]
        investable = equity - sum(fees.values())
        sold_fee_share = fees.pop("_sold", 0.0)
        for sym, w in sorted(targets.items()):
            price = float(daily[sym].loc[:last_day].iloc[-1])
            fee = fees[sym] + sold_fee_share * w
            why = ("Benchmark: the whole $10,000 in SPY on the first day, never traded again."
                   if strategy == "etf_spy_hold_v1" else etf_reason(sym, w, month, past))
            con.execute(
                """INSERT OR IGNORE INTO paper_trades (strategy, ticker, event_ticker, side, quantity, entry_price,
                   entry_fee, decided_at, logged_at, est_prob, reasoning) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (strategy, sym, None, "long", investable * w / price, price, fee, day, now.isoformat(), None, why))
            made.append({"strategy": strategy, "ticker": sym, "weight": w})
    return made


def run(con: sqlite3.Connection, now: datetime | None = None, p_yes_model=None, nowcast_for=None,
        sigma: float = 0.15) -> dict:
    now = now or datetime.now(timezone.utc)
    settled = settle_kalshi(con)
    k = run_kalshi(con, now, p_yes_model or (lambda p: p), nowcast_for or (lambda e: None), sigma)
    e = run_etf(con, now)
    for t in k:
        notify(con, now.isoformat(), "info", "paper",
               f"paper trade: {STRATEGIES[t['strategy']].name} bought {t['contracts']} {t['side'].upper()} {t['ticker']}",
               f"paper:{t['strategy']}:{t['ticker']}")
    if settled:
        notify(con, now.isoformat(), "info", "paper", f"{settled} paper position(s) settled", None)
    return {"settled": settled, "kalshi_trades": len(k), "etf_orders": len(e)}
