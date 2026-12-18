"""Performance and evidence statistics shared by the research registry and the dashboard.

Includes the Probabilistic and Deflated Sharpe Ratios (Bailey & Lopez de Prado, 2012 and 2014):
- PSR: probability the true Sharpe is above a benchmark, given the sample's length, skew and fat tails.
- DSR: PSR against the best Sharpe you'd expect from luck alone after N tries. It's the number
  that answers "is this still impressive given how many things we tested?"
"""

import math
import statistics

EULER_GAMMA = 0.5772156649015329


def norm_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def norm_ppf(p: float) -> float:
    """Inverse normal CDF (Acklam's rational approximation, |error| < 1.2e-9)."""
    if not 0 < p < 1:
        raise ValueError("p must be in (0, 1)")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02,
         -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01,
         -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00,
         4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00]
    lo, hi = 0.02425, 1 - 0.02425
    if p < lo:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > hi:
        return -norm_ppf(1 - p)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
        (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def max_drawdown(equity: list[float]) -> float:
    """Largest peak-to-trough fall, as a negative fraction (0 if it never fell)."""
    peak, worst = -math.inf, 0.0
    for v in equity:
        peak = max(peak, v)
        if peak > 0:
            worst = min(worst, v / peak - 1)
    return worst


def sharpe(returns: list[float], periods_per_year: float, rf: list[float] | None = None) -> float | None:
    if len(returns) < 2:
        return None
    ex = [r - (rf[i] if rf else 0.0) for i, r in enumerate(returns)]
    sd = statistics.stdev(ex)
    if sd == 0:
        return None
    return statistics.mean(ex) / sd * math.sqrt(periods_per_year)


def moments(x: list[float]) -> tuple[float, float]:
    """Sample skewness and (non-excess) kurtosis."""
    n = len(x)
    m = sum(x) / n
    m2 = sum((v - m) ** 2 for v in x) / n
    if m2 == 0:
        return 0.0, 3.0
    m3 = sum((v - m) ** 3 for v in x) / n
    m4 = sum((v - m) ** 4 for v in x) / n
    return m3 / m2 ** 1.5, m4 / m2 ** 2


def psr(sr: float, n: int, skew: float, kurt: float, sr_benchmark: float = 0.0) -> float:
    """Probabilistic Sharpe Ratio. `sr` and `sr_benchmark` are PER-PERIOD (not annualized)."""
    denom = math.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr ** 2, 1e-12))
    return norm_cdf((sr - sr_benchmark) * math.sqrt(n - 1) / denom)


def expected_max_sharpe(n_trials: int, sr_variance: float) -> float:
    """Expected best per-period Sharpe among n_trials strategies with zero true skill."""
    if n_trials < 2:
        return 0.0
    return math.sqrt(sr_variance) * ((1 - EULER_GAMMA) * norm_ppf(1 - 1 / n_trials)
                                     + EULER_GAMMA * norm_ppf(1 - 1 / (n_trials * math.e)))


def dsr(returns: list[float], n_trials: int, sr_variance: float | None = None) -> dict:
    """Deflated Sharpe for one return series after n_trials tries.

    If the spread of Sharpe ratios across trials isn't known, use the variance of the Sharpe
    estimator itself, (1 + SR^2/2) / (T - 1): a standard, conservative-enough stand-in.
    """
    n = len(returns)
    sd = statistics.stdev(returns)
    sr = statistics.mean(returns) / sd if sd else 0.0
    skew, kurt = moments(returns)
    var = sr_variance if sr_variance is not None else (1 + sr ** 2 / 2) / (n - 1)
    sr0 = expected_max_sharpe(n_trials, var)
    return {"sr_per_period": sr, "psr_vs_zero": psr(sr, n, skew, kurt), "sr_luck_threshold": sr0,
            "dsr": psr(sr, n, skew, kurt, sr0), "n": n, "trials": n_trials, "skew": skew, "kurtosis": kurt}


def verdict_from_ci(lo: float, hi: float, higher_is_better: bool = True) -> str:
    """Plain-language label for a 95% interval of 'strategy minus benchmark'."""
    if not higher_is_better:
        lo, hi = -hi, -lo
    if lo > 0:
        return "evidence of an edge"
    if hi < 0:
        return "worse than benchmark"
    return "no evidence of an edge"
