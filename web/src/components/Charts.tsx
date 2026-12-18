// SVG charts for the research views. Each has a hover readout, recessive axes, and a legend when it
// shows more than one series. Colors come from CSS tokens so light and dark mode both work.
import { useState, type ReactNode } from "react";

/* ---------- color scales ---------- */

/** Diverging fill: red below zero, gray at zero, green above. Capped so text stays readable. */
export function divColor(v: number | null | undefined, max: number): string {
  if (v === null || v === undefined || !Number.isFinite(v) || max <= 0) return "transparent";
  const p = Math.min(1, Math.abs(v) / max) * 72;
  return `color-mix(in srgb, var(${v >= 0 ? "--pos" : "--neg"}) ${p.toFixed(0)}%, var(--surface-3))`;
}

/** Sequential fill (one hue): surface -> accent. */
export function seqColor(v: number | null | undefined, lo: number, hi: number): string {
  if (v === null || v === undefined || !Number.isFinite(v) || hi <= lo) return "transparent";
  const p = Math.max(0, Math.min(1, (v - lo) / (hi - lo))) * 80;
  return `color-mix(in srgb, var(--accent) ${p.toFixed(0)}%, var(--surface-3))`;
}

/* ---------- bars ---------- */

/** Vertical bars with a hover value. One series, so no legend. */
export function Bars({ items, height = 200, format = (v) => `${(v * 100).toFixed(0)}%`, color = "--series-1", highlight, ariaLabel = "Bar chart" }: {
  items: { label: string; value: number; note?: string }[];
  height?: number;
  format?: (v: number) => string;
  color?: string;
  highlight?: (i: number) => boolean;
  ariaLabel?: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  if (!items.length) return <div className="empty">No data.</div>;
  const W = 640;
  const pad = { l: 6, r: 6, t: 20, b: 30 };
  const max = Math.max(...items.map((d) => d.value), 1e-9);
  const bw = (W - pad.l - pad.r) / items.length;
  const gap = Math.min(6, bw * 0.28);
  const h = height - pad.t - pad.b;
  const every = Math.ceil(items.length / 9);
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${height}`} width="100%" role="img" aria-label={ariaLabel} style={{ display: "block" }}>
        <line x1={pad.l} x2={W - pad.r} y1={pad.t + h} y2={pad.t + h} stroke="var(--axis)" />
        {items.map((d, i) => {
          const bh = Math.max((d.value / max) * h, d.value > 0 ? 1.5 : 0);
          const x = pad.l + i * bw + gap / 2;
          const y = pad.t + h - bh;
          const fill = highlight?.(i) ? "var(--accent)" : `var(${color})`;
          return (
            <g key={i} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={pad.l + i * bw} y={pad.t} width={bw} height={h} fill="transparent" />
              <path d={roundedTop(x, y, bw - gap, bh, Math.min(4, (bw - gap) / 2))} fill={fill} opacity={hover === null || hover === i ? 1 : 0.5} />
              {(i % every === 0 || hover === i) && (
                <text x={x + (bw - gap) / 2} y={height - 10} textAnchor="middle" fontSize="11" fill={hover === i ? "var(--text-primary)" : "var(--text-muted)"}>{d.label}</text>
              )}
              {hover === i && <text x={x + (bw - gap) / 2} y={Math.max(y - 6, 12)} textAnchor="middle" fontSize="12" fontWeight="600" fill="var(--text-primary)">{format(d.value)}</text>}
            </g>
          );
        })}
      </svg>
      {hover !== null && items[hover].note && <div className="faint">{items[hover].label}: {items[hover].note}</div>}
    </div>
  );
}

function roundedTop(x: number, y: number, w: number, h: number, r: number) {
  if (h <= 0 || w <= 0) return "";
  r = Math.min(r, h);
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
}

/* ---------- histogram ---------- */

export function Histogram({ values, bins = 20, format = (v) => v.toFixed(2), marker, color = "--series-1", height = 190, xLabel, domain }: {
  values: number[]; bins?: number; format?: (v: number) => string; marker?: { at: number; label: string }; color?: string; height?: number; xLabel?: string; domain?: [number, number];
}) {
  const [hover, setHover] = useState<number | null>(null);
  if (values.length < 2) return <div className="empty">Not enough observations for a distribution.</div>;
  const lo = domain?.[0] ?? Math.min(...values);
  const hi = domain?.[1] ?? Math.max(...values);
  const width = (hi - lo) / bins || 1;
  const counts = Array.from({ length: bins }, () => 0);
  for (const v of values) counts[Math.min(bins - 1, Math.max(0, Math.floor((v - lo) / width)))]++;
  const W = 640;
  const pad = { l: 6, r: 6, t: 16, b: xLabel ? 40 : 26 };
  const h = height - pad.t - pad.b;
  const max = Math.max(...counts);
  const bw = (W - pad.l - pad.r) / bins;
  const sx = (v: number) => pad.l + ((v - lo) / (hi - lo || 1)) * (W - pad.l - pad.r);
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${height}`} width="100%" style={{ display: "block" }} role="img" aria-label={`Histogram of ${values.length} values`}>
        <line x1={pad.l} x2={W - pad.r} y1={pad.t + h} y2={pad.t + h} stroke="var(--axis)" />
        {counts.map((c, i) => {
          const bh = (c / max) * h;
          return (
            <g key={i} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={pad.l + i * bw} y={pad.t} width={bw} height={h} fill="transparent" />
              <path d={roundedTop(pad.l + i * bw + 1, pad.t + h - bh, bw - 2, bh, 2)} fill={`var(${color})`} opacity={hover === null || hover === i ? 0.9 : 0.45} />
            </g>
          );
        })}
        {marker && marker.at >= lo && marker.at <= hi && (
          <g>
            <line x1={sx(marker.at)} x2={sx(marker.at)} y1={pad.t - 4} y2={pad.t + h} stroke="var(--text-secondary)" strokeDasharray="3 3" />
            <text x={sx(marker.at) + 4} y={pad.t + 6} fontSize="11" fill="var(--text-secondary)">{marker.label}</text>
          </g>
        )}
        <text x={pad.l} y={pad.t + h + 16} fontSize="11" fill="var(--text-muted)">{format(lo)}</text>
        <text x={W - pad.r} y={pad.t + h + 16} fontSize="11" textAnchor="end" fill="var(--text-muted)">{format(hi)}</text>
        {xLabel && <text x={W / 2} y={height - 4} fontSize="11" textAnchor="middle" fill="var(--text-muted)">{xLabel}</text>}
        {hover !== null && (
          <text x={W / 2} y={12} fontSize="12" textAnchor="middle" fill="var(--text-primary)" fontWeight="600">
            {format(lo + hover * width)} to {format(lo + (hover + 1) * width)}: {counts[hover]} ({((counts[hover] / values.length) * 100).toFixed(0)}%)
          </text>
        )}
      </svg>
    </div>
  );
}

/* ---------- scatter ---------- */

export type ScatterGroup = { name: string; color: string; points: { x: number; y: number; label?: string }[] };

/** Probability-vs-probability scatter with the diagonal. Groups get a legend. */
export function ProbScatter({ groups, xLabel, yLabel, size = 340 }: { groups: ScatterGroup[]; xLabel: string; yLabel: string; size?: number }) {
  const [hover, setHover] = useState<string | null>(null);
  const S = size;
  const p = 34;
  const sc = (v: number) => p + v * (S - 2 * p);
  return (
    <div>
      {groups.length > 1 && (
        <div className="legend" style={{ marginBottom: 6 }}>
          {groups.map((g) => <span key={g.name}><i style={{ background: `var(${g.color})`, height: 8, width: 8, borderRadius: 4 }} />{g.name} ({g.points.length})</span>)}
        </div>
      )}
      <svg viewBox={`0 0 ${S} ${S}`} width="100%" style={{ maxWidth: S + 60, display: "block" }} role="img" aria-label={`${yLabel} against ${xLabel}`}>
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line x1={sc(0)} x2={sc(1)} y1={S - sc(t)} y2={S - sc(t)} stroke="var(--grid)" />
            <text x={p - 6} y={S - sc(t) + 4} fontSize="10" textAnchor="end" fill="var(--text-muted)">{t * 100}%</text>
            <text x={sc(t)} y={S - p + 14} fontSize="10" textAnchor="middle" fill="var(--text-muted)">{t * 100}%</text>
          </g>
        ))}
        <line x1={sc(0)} y1={S - sc(0)} x2={sc(1)} y2={S - sc(1)} stroke="var(--axis)" strokeDasharray="4 4" />
        <text x={sc(0.5)} y={S - 4} fontSize="10.5" textAnchor="middle" fill="var(--text-secondary)">{xLabel}</text>
        <text x={10} y={sc(0.5)} fontSize="10.5" textAnchor="middle" fill="var(--text-secondary)" transform={`rotate(-90 10 ${sc(0.5)})`}>{yLabel}</text>
        {groups.map((g) => g.points.map((q, i) => (
          <circle key={g.name + i} cx={sc(q.x)} cy={S - sc(q.y)} r={3.4} fill={`var(${g.color})`} fillOpacity={0.75} stroke="var(--surface-1)" strokeWidth="1"
            onMouseEnter={() => setHover(`${q.label ? q.label + ": " : ""}${xLabel} ${(q.x * 100).toFixed(0)}%, ${yLabel} ${(q.y * 100).toFixed(0)}%`)} onMouseLeave={() => setHover(null)} />
        )))}
        {hover && <text x={sc(0)} y={p - 14} fontSize="11" fill="var(--text-primary)">{hover}</text>}
      </svg>
    </div>
  );
}

/** Calibration: forecast vs observed frequency with the diagonal, bubble size = sample size. */
export function CalibrationPlot({ series, xLabel = "market price", yLabel = "how often YES" }: { series: { name: string; color: string; points: { x: number; y: number; n: number }[] }[]; xLabel?: string; yLabel?: string }) {
  const [hover, setHover] = useState<string | null>(null);
  const S = 320;
  const p = 34;
  const sc = (v: number) => p + v * (S - 2 * p);
  return (
    <div>
      <div className="legend" style={{ marginBottom: 6 }}>
        {series.map((s) => <span key={s.name}><i style={{ background: `var(${s.color})` }} />{s.name}</span>)}
        <span><i style={{ background: "repeating-linear-gradient(90deg, var(--axis) 0 4px, transparent 4px 7px)" }} />perfect calibration</span>
      </div>
      <svg viewBox={`0 0 ${S} ${S}`} width="100%" style={{ maxWidth: 400, display: "block" }} role="img" aria-label="Calibration plot">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line x1={sc(0)} x2={sc(1)} y1={S - sc(t)} y2={S - sc(t)} stroke="var(--grid)" />
            <text x={p - 6} y={S - sc(t) + 4} fontSize="10" textAnchor="end" fill="var(--text-muted)">{t * 100}%</text>
            <text x={sc(t)} y={S - p + 14} fontSize="10" textAnchor="middle" fill="var(--text-muted)">{t * 100}%</text>
          </g>
        ))}
        <line x1={sc(0)} y1={S - sc(0)} x2={sc(1)} y2={S - sc(1)} stroke="var(--axis)" strokeDasharray="4 4" />
        <text x={sc(0.5)} y={S - 4} fontSize="10.5" textAnchor="middle" fill="var(--text-secondary)">{xLabel}</text>
        <text x={10} y={sc(0.5)} fontSize="10.5" textAnchor="middle" fill="var(--text-secondary)" transform={`rotate(-90 10 ${sc(0.5)})`}>{yLabel}</text>
        {series.map((s) => (
          <g key={s.name}>
            <polyline points={s.points.map((q) => `${sc(q.x)},${S - sc(q.y)}`).join(" ")} fill="none" stroke={`var(${s.color})`} strokeWidth="2" />
            {s.points.map((q, i) => (
              <circle key={i} cx={sc(q.x)} cy={S - sc(q.y)} r={Math.max(4, Math.min(9, Math.sqrt(q.n)))} fill={`var(${s.color})`} stroke="var(--surface-1)" strokeWidth="2"
                onMouseEnter={() => setHover(`${s.name}: priced ${(q.x * 100).toFixed(0)}%, happened ${(q.y * 100).toFixed(0)}% (n=${q.n})`)} onMouseLeave={() => setHover(null)} />
            ))}
          </g>
        ))}
        {hover && <text x={sc(0)} y={p - 14} fontSize="11" fill="var(--text-primary)">{hover}</text>}
      </svg>
    </div>
  );
}

/* ---------- heatmap ---------- */

export function Heatmap({ rows, cols, value, format, scale, cellTitle, minCol = 40, labelWidth = 64 }: {
  rows: string[]; cols: string[]; value: (r: number, c: number) => number | null; format: (v: number) => string;
  scale: (v: number | null) => string; cellTitle?: (r: number, c: number, v: number | null) => string; minCol?: number; labelWidth?: number;
}) {
  return (
    <div className="scroll-x">
      <div className="heat" style={{ gridTemplateColumns: `${labelWidth}px repeat(${cols.length}, minmax(${minCol}px, 1fr))`, minWidth: labelWidth + cols.length * minCol }}>
        <div />
        {cols.map((c) => <div key={c} className="h-col">{c}</div>)}
        {rows.map((r, i) => (
          <Row key={r} label={r}>
            {cols.map((c, j) => {
              const v = value(i, j);
              return (
                <div key={c} className={`h-cell ${v === null ? "none" : ""}`} style={{ background: scale(v) }} title={cellTitle ? cellTitle(i, j, v) : `${r} ${c}: ${v === null ? "no data" : format(v)}`}>
                  {v === null ? "" : format(v)}
                </div>
              );
            })}
          </Row>
        ))}
      </div>
    </div>
  );
}
function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <div className="h-label">{label}</div>
      {children}
    </>
  );
}

export function DivergingLegend({ max, format, lo = "worse", hi = "better" }: { max: number; format: (v: number) => string; lo?: string; hi?: string }) {
  return (
    <div className="scale-legend">
      <span>{lo} {format(-max)}</span>
      <span className="ramp" style={{ background: "linear-gradient(90deg, color-mix(in srgb, var(--neg) 72%, var(--surface-3)), var(--surface-3), color-mix(in srgb, var(--pos) 72%, var(--surface-3)))" }} />
      <span>{format(max)} {hi}</span>
    </div>
  );
}

/* ---------- allocation ---------- */

export function AllocationBar({ items, format }: { items: { label: string; value: number; color: string; note?: string }[]; format: (v: number) => string }) {
  const total = items.reduce((a, b) => a + Math.max(0, b.value), 0);
  if (total <= 0) return <div className="empty">Nothing allocated.</div>;
  return (
    <div>
      <div className="alloc-bar" role="img" aria-label={items.map((i) => `${i.label} ${((i.value / total) * 100).toFixed(1)}%`).join(", ")}>
        {items.filter((i) => i.value > 0).map((i) => <div key={i.label} style={{ width: `${(i.value / total) * 100}%`, background: `var(${i.color})` }} title={`${i.label}: ${format(i.value)}`} />)}
      </div>
      <div className="alloc-legend">
        {items.map((i) => (
          <div key={i.label} style={{ display: "contents" }}>
            <span className="row nowrap" style={{ gap: 0, minWidth: 0 }}><i style={{ background: `var(${i.color})` }} /><span className="ellipsis">{i.label}</span></span>
            <span className="muted">{format(i.value)}</span>
            <span className="faint" style={{ textAlign: "right", minWidth: 44 }}>{((i.value / total) * 100).toFixed(1)}%</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ---------- confidence interval row ---------- */

/** A point estimate with its 95% interval against zero. The domain is shared by rows of one chart. */
export function CIBar({ est, lo, hi, domain, color = "--series-1" }: { est: number; lo: number; hi: number; domain: [number, number]; color?: string }) {
  const [a, b] = domain;
  const x = (v: number) => `${((Math.max(a, Math.min(b, v)) - a) / (b - a)) * 100}%`;
  const tone = lo > 0 ? "--pos" : hi < 0 ? "--neg" : color;
  return (
    <div className="ci-bar" role="img" aria-label={`estimate ${est.toFixed(3)}, 95% interval ${lo.toFixed(3)} to ${hi.toFixed(3)}`}>
      {a < 0 && b > 0 && <div className="axis0" style={{ left: x(0) }} />}
      <div className="range" style={{ left: x(lo), width: `calc(${x(hi)} - ${x(lo)})`, background: `var(${tone})`, opacity: 0.45 }} />
      <div className="pt" style={{ left: x(est), background: `var(${tone})` }} />
    </div>
  );
}

/* ---------- sparkline ---------- */

export function Sparkline({ values, color = "--accent", width = 120, height = 32 }: { values: number[]; color?: string; width?: number; height?: number }) {
  if (values.length < 2) return <span className="faint">—</span>;
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * width},${height - 2 - ((v - lo) / (hi - lo || 1)) * (height - 4)}`).join(" ");
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <polyline points={pts} fill="none" stroke={`var(${color})`} strokeWidth="1.6" strokeLinejoin="round" />
    </svg>
  );
}
