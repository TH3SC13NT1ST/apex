import { useState } from "react";

/** Vertical bar chart in SVG with a hover tooltip per bar. One series, so no legend. */
export function Bars({ items, height = 200, format = (v) => `${(v * 100).toFixed(0)}%`, color = "--series-1", highlight }: {
  items: { label: string; value: number; note?: string }[];
  height?: number;
  format?: (v: number) => string;
  color?: string;
  highlight?: (i: number) => boolean;
}) {
  const [hover, setHover] = useState<number | null>(null);
  if (!items.length) return <div className="empty">No data.</div>;
  const W = 640;
  const pad = { l: 8, r: 8, t: 18, b: 34 };
  const max = Math.max(...items.map((d) => d.value), 1e-9);
  const bw = (W - pad.l - pad.r) / items.length;
  const gap = Math.min(6, bw * 0.25);
  const h = height - pad.t - pad.b;
  const every = Math.ceil(items.length / 10);
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${height}`} width="100%" role="img" aria-label="Bar chart" style={{ display: "block" }}>
        <line x1={pad.l} x2={W - pad.r} y1={pad.t + h} y2={pad.t + h} stroke="var(--axis)" />
        {items.map((d, i) => {
          const bh = Math.max((d.value / max) * h, d.value > 0 ? 1 : 0);
          const x = pad.l + i * bw + gap / 2;
          const y = pad.t + h - bh;
          const fill = highlight?.(i) ? "var(--accent)" : `var(${color})`;
          return (
            <g key={i} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={pad.l + i * bw} y={pad.t} width={bw} height={h} fill="transparent" />
              <path d={roundedTop(x, y, bw - gap, bh, Math.min(4, (bw - gap) / 2))} fill={fill} opacity={hover === null || hover === i ? 1 : 0.55} />
              {i % every === 0 && (
                <text x={x + (bw - gap) / 2} y={height - 14} textAnchor="middle" fontSize="11" fill="var(--text-secondary)">{d.label}</text>
              )}
              {hover === i && (
                <text x={x + (bw - gap) / 2} y={Math.max(y - 5, 12)} textAnchor="middle" fontSize="12" fontWeight="600" fill="var(--text-primary)">{format(d.value)}</text>
              )}
            </g>
          );
        })}
      </svg>
      {hover !== null && items[hover].note && <div className="faint">{items[hover].label}: {items[hover].note}</div>}
    </div>
  );
}

function roundedTop(x: number, y: number, w: number, h: number, r: number) {
  if (h <= 0) return "";
  r = Math.min(r, h);
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
}

/** Calibration plot: forecast vs observed, with the diagonal. Two series max, direct-labelled. */
export function CalibrationPlot({ series }: { series: { name: string; color: string; points: { x: number; y: number; n: number }[] }[] }) {
  const [hover, setHover] = useState<string | null>(null);
  const S = 300;
  const p = 32;
  const sc = (v: number) => p + v * (S - 2 * p);
  return (
    <svg viewBox={`0 0 ${S} ${S}`} width="100%" style={{ maxWidth: 380, display: "block" }} role="img" aria-label="Calibration plot">
      {[0, 0.25, 0.5, 0.75, 1].map((t) => (
        <g key={t}>
          <line x1={sc(0)} x2={sc(1)} y1={S - sc(t)} y2={S - sc(t)} stroke="var(--grid)" />
          <text x={p - 6} y={S - sc(t) + 4} fontSize="10" textAnchor="end" fill="var(--text-muted)">{t * 100}%</text>
          <text x={sc(t)} y={S - p + 14} fontSize="10" textAnchor="middle" fill="var(--text-muted)">{t * 100}%</text>
        </g>
      ))}
      <line x1={sc(0)} y1={S - sc(0)} x2={sc(1)} y2={S - sc(1)} stroke="var(--axis)" strokeDasharray="4 4" />
      <text x={sc(0.5)} y={S - 4} fontSize="10" textAnchor="middle" fill="var(--text-secondary)">market price</text>
      <text x={10} y={sc(0.5)} fontSize="10" textAnchor="middle" fill="var(--text-secondary)" transform={`rotate(-90 10 ${sc(0.5)})`}>how often YES</text>
      {series.map((s) => (
        <g key={s.name}>
          <polyline points={s.points.map((q) => `${sc(q.x)},${S - sc(q.y)}`).join(" ")} fill="none" stroke={`var(${s.color})`} strokeWidth="2" />
          {s.points.map((q, i) => (
            <circle key={i} cx={sc(q.x)} cy={S - sc(q.y)} r={Math.max(3.5, Math.min(8, Math.sqrt(q.n)))} fill={`var(${s.color})`} stroke="var(--surface-1)" strokeWidth="2"
              onMouseEnter={() => setHover(`${s.name}: priced ${(q.x * 100).toFixed(0)}%, happened ${(q.y * 100).toFixed(0)}% (n=${q.n})`)} onMouseLeave={() => setHover(null)} />
          ))}
        </g>
      ))}
      {hover && <text x={sc(0)} y={p - 12} fontSize="11" fill="var(--text-primary)">{hover}</text>}
    </svg>
  );
}
