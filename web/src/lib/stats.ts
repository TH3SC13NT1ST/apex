// Statistics for the in-browser research lab. Mirrors src/metrics.py; tests check they agree.

export const mean = (x: number[]) => x.reduce((a, b) => a + b, 0) / x.length;

export function stdev(x: number[]): number {
  const m = mean(x);
  return Math.sqrt(x.reduce((a, v) => a + (v - m) ** 2, 0) / (x.length - 1));
}

export function normCdf(x: number): number {
  return 0.5 * (1 + erf(x / Math.SQRT2));
}

function erf(x: number): number {
  const s = Math.sign(x);
  x = Math.abs(x);
  // Numerical Recipes' Chebyshev fit of erfc: absolute error below 1.2e-7 everywhere.
  const t = 1 / (1 + 0.5 * x);
  const y =
    1 -
    t *
      Math.exp(
        -x * x - 1.26551223 + t * (1.00002368 + t * (0.37409196 + t * (0.09678418 + t * (-0.18628806 +
          t * (0.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (-0.82215223 + t * 0.17087277)))))))),
      );
  return s * y;
}

export function normPpf(p: number): number {
  const a = [-3.969683028665376e1, 2.209460984245205e2, -2.759285104469687e2, 1.38357751867269e2, -3.066479806614716e1, 2.506628277459239];
  const b = [-5.447609879822406e1, 1.615858368580409e2, -1.556989798598866e2, 6.680131188771972e1, -1.328068155288572e1];
  const c = [-7.784894002430293e-3, -3.223964580411365e-1, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
  const d = [7.784695709041462e-3, 3.224671290700398e-1, 2.445134137142996, 3.754408661907416];
  const lo = 0.02425;
  if (p < lo) {
    const q = Math.sqrt(-2 * Math.log(p));
    return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  if (p > 1 - lo) return -normPpf(1 - p);
  const q = p - 0.5;
  const r = q * q;
  return ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q) /
    (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}

export function maxDrawdown(wealth: number[]): number {
  let peak = -Infinity;
  let worst = 0;
  for (const v of wealth) {
    peak = Math.max(peak, v);
    if (peak > 0) worst = Math.min(worst, v / peak - 1);
  }
  return worst;
}

export function drawdownSeries(wealth: number[]): number[] {
  let peak = -Infinity;
  return wealth.map((v) => {
    peak = Math.max(peak, v);
    return v / peak - 1;
  });
}

export function moments(x: number[]): { skew: number; kurt: number } {
  const n = x.length;
  const m = mean(x);
  const m2 = x.reduce((a, v) => a + (v - m) ** 2, 0) / n;
  if (m2 === 0) return { skew: 0, kurt: 3 };
  const m3 = x.reduce((a, v) => a + (v - m) ** 3, 0) / n;
  const m4 = x.reduce((a, v) => a + (v - m) ** 4, 0) / n;
  return { skew: m3 / m2 ** 1.5, kurt: m4 / m2 ** 2 };
}

export function psr(sr: number, n: number, skew: number, kurt: number, srBench = 0): number {
  const denom = Math.sqrt(Math.max(1 - skew * sr + ((kurt - 1) / 4) * sr * sr, 1e-12));
  return normCdf(((sr - srBench) * Math.sqrt(n - 1)) / denom);
}

const EULER_GAMMA = 0.5772156649015329;

export function expectedMaxSharpe(trials: number, variance: number): number {
  if (trials < 2) return 0;
  return Math.sqrt(variance) * ((1 - EULER_GAMMA) * normPpf(1 - 1 / trials) + EULER_GAMMA * normPpf(1 - 1 / (trials * Math.E)));
}

export function deflatedSharpe(returns: number[], trials: number) {
  const n = returns.length;
  const sd = stdev(returns);
  const sr = sd ? mean(returns) / sd : 0;
  const { skew, kurt } = moments(returns);
  const variance = (1 + (sr * sr) / 2) / (n - 1);
  const sr0 = expectedMaxSharpe(trials, variance);
  return { srPerPeriod: sr, psrVsZero: psr(sr, n, skew, kurt), luckThreshold: sr0, dsr: psr(sr, n, skew, kurt, sr0), n, trials };
}

// Deterministic PRNG so the same inputs always give the same interval (mulberry32).
export function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function quantile(sorted: number[], q: number): number {
  return sorted[Math.min(sorted.length - 1, Math.max(0, Math.floor(q * sorted.length)))];
}

export function verdict(lo: number, hi: number): "evidence of an edge" | "no evidence of an edge" | "worse than benchmark" {
  if (lo > 0) return "evidence of an edge";
  if (hi < 0) return "worse than benchmark";
  return "no evidence of an edge";
}
