"""How forecasts are judged. Everything is computed from (probability, outcome) pairs.

- Brier score and log loss: strictly proper scoring rules (Gneiting & Raftery, 2007), so a model
  can't improve them by shading its probabilities away from what it believes.
- Murphy (1973) decomposition: Brier = reliability - resolution + uncertainty. Reliability is the
  calibration error; resolution is how much the forecasts separate outcomes.
- Expected calibration error and a reliability table for the dashboard's calibration chart.
- Selective prediction: accuracy reported together with coverage, at several abstention levels,
  plus the area under the risk-coverage curve. A model can't look perfect by refusing to answer.
- Paired, cluster bootstrap of the score difference between two models on the same rows, resampling
  whole events (contracts in one CPI release are strongly correlated).
- Holm and Benjamini-Hochberg corrections for the number of hypotheses tested.
"""

import math

import numpy as np

EPS = 1e-6


def _arr(x) -> np.ndarray:
    return np.asarray(x, dtype=float)


def clip(p) -> np.ndarray:
    return np.clip(_arr(p), EPS, 1 - EPS)


def brier(p, y) -> float:
    p, y = _arr(p), _arr(y)
    return float(np.mean((p - y) ** 2))


def log_loss(p, y) -> float:
    p, y = clip(p), _arr(y)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def accuracy(p, y) -> float:
    p, y = _arr(p), _arr(y)
    return float(np.mean((p >= 0.5) == (y == 1)))


def precision_recall(p, y, threshold: float = 0.5) -> dict:
    p, y = _arr(p), _arr(y)
    pred = p >= threshold
    tp = float(np.sum(pred & (y == 1)))
    fp = float(np.sum(pred & (y == 0)))
    fn = float(np.sum(~pred & (y == 1)))
    return {"precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None}


def reliability_table(p, y, n_bins: int = 10) -> list[dict]:
    p, y = _arr(p), _arr(y)
    idx = np.minimum((p * n_bins).astype(int), n_bins - 1)
    out = []
    for b in range(n_bins):
        m = idx == b
        if m.any():
            out.append({"bin": b, "lo": b / n_bins, "hi": (b + 1) / n_bins, "n": int(m.sum()),
                        "mean_p": float(p[m].mean()), "freq": float(y[m].mean())})
    return out


def ece(p, y, n_bins: int = 10) -> float:
    """Expected calibration error: the sample-weighted gap between stated and observed frequency."""
    n = len(_arr(p))
    return float(sum(r["n"] / n * abs(r["mean_p"] - r["freq"]) for r in reliability_table(p, y, n_bins)))


def murphy(p, y, n_bins: int = 10) -> dict:
    p, y = _arr(p), _arr(y)
    n, base = len(p), float(y.mean())
    rel = sum(r["n"] * (r["mean_p"] - r["freq"]) ** 2 for r in reliability_table(p, y, n_bins)) / n
    res = sum(r["n"] * (r["freq"] - base) ** 2 for r in reliability_table(p, y, n_bins)) / n
    return {"reliability": float(rel), "resolution": float(res), "uncertainty": base * (1 - base)}


def selective(p, y, uncertainty=None, coverages=(1.0, 0.8, 0.6, 0.4, 0.2)) -> dict:
    """Accuracy and Brier when the model answers only its most confident share of cases.

    Confidence is |p - 0.5| unless an explicit per-row uncertainty is given (lower = more sure).
    Returns the points and the area under the risk-coverage curve (lower is better), where risk is
    the error rate of the answered cases.
    """
    p, y = _arr(p), _arr(y)
    n = len(p)
    score = -_arr(uncertainty) if uncertainty is not None else np.abs(p - 0.5)
    order = np.argsort(-score, kind="stable")
    wrong = ((p >= 0.5) != (y == 1)).astype(float)[order]
    sq = ((p - y) ** 2)[order]
    pts = []
    for c in coverages:
        k = max(1, int(round(c * n)))
        pts.append({"coverage": k / n, "answered": k, "accuracy": float(1 - wrong[:k].mean()),
                    "brier": float(sq[:k].mean())})
    risk = np.cumsum(wrong) / np.arange(1, n + 1)
    return {"points": pts, "aurc": float(risk.mean())}


def summary(p, y, events=None) -> dict:
    p, y = _arr(p), _arr(y)
    out = {"n": int(len(p)), "brier": brier(p, y), "log_loss": log_loss(p, y), "accuracy": accuracy(p, y),
           "ece": ece(p, y), **murphy(p, y), **precision_recall(p, y), "selective": selective(p, y),
           "reliability_table": reliability_table(p, y)}
    if events is not None:
        out["events"] = int(len(set(events)))
    return out


# ---------- comparing two models ----------

def paired_bootstrap(loss_a, loss_b, clusters, n_boot: int = 2000, seed: int = 0) -> dict:
    """Bootstrap of mean(loss_a - loss_b), resampling clusters (events). Negative = A better.

    Returns the mean difference, a 95% interval and a one-sided p-value for "A is better than B"
    (the share of resamples where A is not better, with the usual +1 correction).
    """
    d = _arr(loss_a) - _arr(loss_b)
    clusters = np.asarray(clusters)
    uniq, inv = np.unique(clusters, return_inverse=True)
    k = len(uniq)
    sums = np.bincount(inv, weights=d, minlength=k)
    counts = np.bincount(inv, minlength=k).astype(float)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, k, size=(n_boot, k))
    stats = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    lo, hi = np.quantile(stats, [0.025, 0.975])
    p_better = (1 + np.sum(stats >= 0)) / (n_boot + 1)
    return {"diff": float(d.mean()), "ci": [float(lo), float(hi)], "p_one_sided": float(p_better),
            "clusters": int(k), "n": int(len(d))}


def sq_loss(p, y) -> np.ndarray:
    return (_arr(p) - _arr(y)) ** 2


def log_losses(p, y) -> np.ndarray:
    p, y = clip(p), _arr(y)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


# ---------- multiple testing ----------

def holm(pvalues: list[float], alpha: float = 0.05) -> list[bool]:
    """Holm (1979) step-down: controls the family-wise error rate. True = reject the null."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    reject = [False] * m
    for rank, i in enumerate(order):
        if pvalues[i] <= alpha / (m - rank):
            reject[i] = True
        else:
            break
    return reject


def benjamini_hochberg(pvalues: list[float], q: float = 0.10) -> list[bool]:
    """Benjamini-Hochberg (1995): controls the false discovery rate."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    k_max = 0
    for rank, i in enumerate(order, 1):
        if pvalues[i] <= q * rank / m:
            k_max = rank
    keep = set(order[:k_max])
    return [i in keep for i in range(m)]


def binom_two_sided(k: int, n: int, p: float) -> float:
    """Exact two-sided binomial p-value (sum of outcomes no more likely than the observed one)."""
    if n == 0:
        return 1.0
    p = min(max(p, 1e-12), 1 - 1e-12)
    logpmf = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p)
              + (n - i) * math.log(1 - p) for i in range(n + 1)]
    obs = logpmf[k]
    return float(min(1.0, sum(math.exp(v) for v in logpmf if v <= obs + 1e-9)))


def poisson_binomial_pmf(probs) -> np.ndarray:
    """Exact distribution of the number of YES outcomes for independent events with these probabilities."""
    pmf = np.zeros(len(probs) + 1)
    pmf[0] = 1.0
    for i, q in enumerate(_arr(probs), 1):
        pmf[1:i + 1] = pmf[1:i + 1] * (1 - q) + pmf[:i] * q
        pmf[0] *= 1 - q
    return pmf


def poisson_binomial_z(probs, outcomes) -> tuple[float, float]:
    """Are these outcomes consistent with these stated probabilities?

    Returns z = (hits - sum p) / sqrt(sum p(1-p)) as an effect size and a two-sided p-value. The
    p-value is exact (sum of outcomes no more likely than the observed count) up to 3,000 forecasts,
    because the normal approximation is poor for probabilities near 0 or 1; above that, normal."""
    p, y = _arr(probs), _arr(outcomes)
    var = float(np.sum(p * (1 - p)))
    if var <= 0:
        return 0.0, 1.0
    z = float((y.sum() - p.sum()) / math.sqrt(var))
    if len(p) <= 3000:
        pmf = poisson_binomial_pmf(p)
        k = int(round(y.sum()))
        return z, float(min(1.0, pmf[pmf <= pmf[k] * (1 + 1e-9)].sum()))
    return z, float(math.erfc(abs(z) / math.sqrt(2)))
