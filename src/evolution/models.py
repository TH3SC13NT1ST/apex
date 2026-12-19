"""The model zoo for CPI bracket probabilities, and walk-forward evaluation.

Every model has the same two steps: `fit(train_rows)` and `predict(fitted, rows) -> (p, uncertainty)`.
A prediction of NaN means "this model can't say" (for example no nowcast was published yet); the arena
compares models only on rows where both made a prediction.

Walk-forward: for each month, a model is fitted only on contracts that CLOSED before the earliest
snapshot of that month, then predicts that month. Nothing a model sees was unknown at the time.

Simple models come first on purpose. A complicated model has to beat these, on the same rows, by more
than chance, before anyone should believe it.
"""

import math
from dataclasses import dataclass, field

import numpy as np

MIN_TRAIN_MONTHS = 12


def logit(p) -> np.ndarray:
    p = np.clip(np.asarray(p, dtype=float), 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def sigmoid(z) -> np.ndarray:
    return 1 / (1 + np.exp(-np.asarray(z, dtype=float)))


def col(rows: list[dict], key: str) -> np.ndarray:
    return np.array([np.nan if r.get(key) is None else float(r[key]) for r in rows])


# ---------- small numerical building blocks ----------

def fit_logistic(X: np.ndarray, y: np.ndarray, prior_var: float = 25.0, iters: int = 50) -> tuple[np.ndarray, np.ndarray]:
    """MAP logistic regression with a N(0, prior_var) prior on each coefficient (an intercept is added).
    Newton-Raphson. Returns (coefficients, posterior covariance from the Laplace approximation)."""
    X1 = np.column_stack([np.ones(len(X)), X])
    w = np.zeros(X1.shape[1])
    prec = np.eye(X1.shape[1]) / prior_var
    prec[0, 0] = 1e-6  # nearly flat prior on the intercept
    for _ in range(iters):
        p = sigmoid(X1 @ w)
        g = X1.T @ (p - y) + prec @ w
        H = (X1 * (p * (1 - p))[:, None]).T @ X1 + prec
        step = np.linalg.solve(H, g)
        w -= step
        if np.max(np.abs(step)) < 1e-8:
            break
    p = sigmoid(X1 @ w)
    H = (X1 * (p * (1 - p))[:, None]).T @ X1 + prec
    return w, np.linalg.inv(H)


def predict_logistic(w: np.ndarray, cov: np.ndarray, X: np.ndarray, bayes: bool = False) -> tuple[np.ndarray, np.ndarray]:
    X1 = np.column_stack([np.ones(len(X)), X])
    mu = X1 @ w
    var = np.einsum("ij,jk,ik->i", X1, cov, X1)
    if bayes:  # MacKay's probit approximation to the posterior predictive
        return sigmoid(mu / np.sqrt(1 + math.pi * var / 8)), np.sqrt(var)
    return sigmoid(mu), np.sqrt(var)


def pava(x: np.ndarray, y: np.ndarray):
    """Isotonic regression (pool adjacent violators). Returns a step function f(x)."""
    order = np.argsort(x, kind="stable")
    xs, ys = x[order], y[order].astype(float)
    blocks = [[ys[i], 1.0, xs[i], xs[i]] for i in range(len(xs))]  # value, weight, x_lo, x_hi
    out = []
    for b in blocks:
        out.append(b)
        while len(out) > 1 and out[-2][0] > out[-1][0]:
            v2, w2, _, hi2 = out.pop()
            v1, w1, lo1, _ = out.pop()
            out.append([(v1 * w1 + v2 * w2) / (w1 + w2), w1 + w2, lo1, hi2])
    los = np.array([b[2] for b in out])
    vals = np.array([b[0] for b in out])

    def f(q):
        i = np.clip(np.searchsorted(los, q, side="right") - 1, 0, len(vals) - 1)
        return vals[i]
    return f


# ---------- the models ----------

@dataclass
class Model:
    id: str
    name: str
    family: str
    description: str
    complexity: int  # rough count of fitted parameters, for "is the extra complexity paying off?"
    fit: callable
    predict: callable
    needs: tuple = field(default_factory=tuple)


def _no_fit(rows):
    return None


def _feature_model(key: str):
    def predict(_, rows):
        p = col(rows, key)
        return p, np.where(np.isnan(p), np.nan, 0.5 - np.abs(p - 0.5))
    return predict


def _market_predict(_, rows):
    p = col(rows, "mid")
    return p, col(rows, "spread")


def _climatology_fit(rows):
    return float(np.mean(col(rows, "outcome")))


def _climatology_predict(rate, rows):
    return np.full(len(rows), rate), np.full(len(rows), 0.5)


def _binned_fit(rows, prior_weight=20.0, n_bins=20):
    mid, y = col(rows, "mid"), col(rows, "outcome")
    idx = np.minimum((mid * n_bins).astype(int), n_bins - 1)
    hits = np.bincount(idx, weights=y, minlength=n_bins)
    psum = np.bincount(idx, weights=mid, minlength=n_bins)
    n = np.bincount(idx, minlength=n_bins).astype(float)
    return hits, psum, n, prior_weight, n_bins


def _binned_predict(f, rows):
    hits, psum, n, w, n_bins = f
    mid = col(rows, "mid")
    idx = np.minimum((mid * n_bins).astype(int), n_bins - 1)
    center = np.where(n[idx] > 0, psum[idx] / np.maximum(n[idx], 1), mid)
    p = (hits[idx] + w * center) / (n[idx] + w)
    return p, 1 / np.sqrt(n[idx] + w)


def _X_platt(rows):
    return logit(col(rows, "mid"))[:, None]


def _X_platt_h(rows):
    lm = logit(col(rows, "mid"))
    h1 = (col(rows, "horizon_h") <= 6).astype(float)
    return np.column_stack([lm, lm * h1, h1])


def _X_beta(rows):
    p = np.clip(col(rows, "mid"), 1e-4, 1 - 1e-4)
    return np.column_stack([np.log(p), -np.log(1 - p)])


def _X_blend(rows):
    return np.column_stack([logit(col(rows, "mid")), logit(col(rows, "nowcast"))])


def _X_bayes(rows):
    lm = logit(col(rows, "mid"))
    nc = col(rows, "nowcast")
    lnc = np.where(np.isnan(nc), lm, logit(np.nan_to_num(nc, nan=0.5)))
    return np.column_stack([lm, lnc - lm, col(rows, "spread"), (col(rows, "horizon_h") <= 6).astype(float)])


def _logit_model(make_X, prior_var=25.0, bayes=False, need=None):
    def fit(rows):
        if need:
            rows = [r for r in rows if r.get(need) is not None]
        X, y = make_X(rows), col(rows, "outcome")
        return fit_logistic(X, y, prior_var)

    def predict(f, rows):
        w, cov = f
        X = make_X(rows)
        ok = ~np.isnan(X).any(axis=1)
        p = np.full(len(rows), np.nan)
        u = np.full(len(rows), np.nan)
        if ok.any():
            p[ok], u[ok] = predict_logistic(w, cov, X[ok], bayes=bayes)
        return p, u
    return fit, predict


def _iso_fit(rows):
    return pava(col(rows, "mid"), col(rows, "outcome"))


def _iso_predict(f, rows):
    p = np.clip(f(col(rows, "mid")), 0.005, 0.995)
    return p, 0.5 - np.abs(p - 0.5)


def _ensemble_predict(_, rows):
    lm, nc = logit(col(rows, "mid")), col(rows, "nowcast")
    p = np.where(np.isnan(nc), np.nan, sigmoid((lm + logit(np.nan_to_num(nc, nan=0.5))) / 2))
    return p, np.abs(col(rows, "mid") - np.nan_to_num(nc, nan=np.nan))


def build_zoo() -> dict[str, Model]:
    platt = _logit_model(_X_platt)
    platt_h = _logit_model(_X_platt_h)
    beta = _logit_model(_X_beta)
    blend = _logit_model(_X_blend, need="nowcast")
    bayes = _logit_model(_X_bayes, prior_var=1.0, bayes=True)
    zoo = [
        Model("market_mid_v1", "Kalshi mid price (market-implied)", "benchmark",
              "The market's own probability: midpoint of the YES bid and ask.", 0, _no_fit, _market_predict),
        Model("climatology_v1", "Base rate", "baseline", "Share of past contracts that resolved YES.", 1,
              _climatology_fit, _climatology_predict),
        Model("last_print_normal_v1", "Last month's CPI, normal curve", "baseline",
              "Bracket probability from a normal curve around last month's print.", 2, _no_fit,
              _feature_model("last"), ("last",)),
        Model("avg12_normal_v1", "12-month average CPI, normal curve", "baseline",
              "Bracket probability from a normal curve around the trailing 12-month mean.", 2, _no_fit,
              _feature_model("avg12"), ("avg12",)),
        Model("nowcast_normal_v1", "Cleveland Fed nowcast, normal curve", "previous model",
              "Bracket probability around the Cleveland Fed nowcast (retired at gate G3).", 2, _no_fit,
              _feature_model("nowcast"), ("nowcast",)),
        Model("market_binned_v1", "Market, binned recalibration", "calibration",
              "5-cent price bins shrunk toward the price (the paper fade strategy's model).", 40,
              _binned_fit, _binned_predict),
        Model("market_platt_v1", "Market, Platt scaling", "calibration",
              "Logistic regression on the logit of the market price (Platt, 1999).", 2, *platt),
        Model("market_platt_horizon_v1", "Market, Platt scaling by horizon", "calibration",
              "Separate logistic recalibration for 1 h and 24 h quotes.", 4, *platt_h),
        Model("market_isotonic_v1", "Market, isotonic recalibration", "calibration",
              "Monotone step-function recalibration (Zadrozny & Elkan, 2002).", 20, _iso_fit, _iso_predict),
        Model("market_beta_v1", "Market, beta calibration", "calibration",
              "Beta calibration of the market price (Kull et al., 2017).", 3, *beta),
        Model("blend_market_nowcast_v1", "Market + nowcast logistic blend", "ensemble",
              "Logistic regression on market and nowcast logits.", 3, *blend, ("nowcast",)),
        Model("ensemble_equal_v1", "Market + nowcast equal-weight ensemble", "ensemble",
              "Average of market and nowcast in log-odds, no fitted weights.", 0, _no_fit, _ensemble_predict,
              ("nowcast",)),
        Model("bayes_logistic_v1", "Bayesian logistic (market, spread, horizon; nowcast gap for CPI)", "bayesian",
              "MAP logistic with a unit Gaussian prior; Laplace posterior gives each prediction an "
              "uncertainty used for abstention.", 5, *bayes),
    ]
    return {m.id: m for m in zoo}


ZOO = build_zoo()
CHAMPION_DEFAULT = "market_mid_v1"


def walk_forward(model: Model, rows: list[dict], min_train_months: int = MIN_TRAIN_MONTHS) -> list[dict]:
    """Out-of-sample predictions for every month after the first `min_train_months`.

    Returns one dict per row: ticker, event, month, as_of, outcome, p, unc, train_rows.
    """
    months = sorted({r["month"] for r in rows})
    out = []
    for m in months[min_train_months:]:
        test = [r for r in rows if r["month"] == m]
        cutoff = min(r["as_of"] for r in test)
        train = [r for r in rows if r["close_time"] < cutoff]
        if not train:
            continue
        assert max(r["close_time"] for r in train) < cutoff  # no look-ahead, ever
        fitted = model.fit(train)
        p, u = model.predict(fitted, test)
        for r, pi, ui in zip(test, p, u):
            out.append({"ticker": r["ticker"], "event_ticker": r["event_ticker"], "month": m, "as_of": r["as_of"],
                        "horizon_h": r["horizon_h"], "mid": r["mid"], "spread": r["spread"], "outcome": r["outcome"],
                        "p": None if np.isnan(pi) else float(pi), "unc": None if np.isnan(ui) else float(ui),
                        "train_rows": len(train), "train_cutoff": cutoff})
    return out


def fit_frozen(model: Model, rows: list[dict]):
    """Fit on all development rows: the frozen version that is scored on forward data."""
    return model.fit(rows)
