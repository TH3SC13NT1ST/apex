import { useState, type ReactNode } from "react";
import { ago, dateTime } from "../lib/format";

export function Tile({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: "up" | "down" | null }) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className={`tile-value ${tone ?? ""}`}>{value}</div>
      {note !== undefined && <div className="tile-note">{note}</div>}
    </div>
  );
}

export const toneOf = (v: number | null | undefined) => (v === null || v === undefined || Math.abs(v) < 1e-9 ? null : v > 0 ? "up" : "down");

export function Card({ title, right, children, className = "" }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <div className="card-head">
          {title && <h2>{title}</h2>}
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

const VERDICT_TONE: Record<string, string> = {
  "evidence of an edge": "good",
  "beats the market": "good",
  "market well calibrated": "info",
  "collecting data": "info",
  "ready for evaluation": "info",
  "no evidence of an edge": "warn",
  "no better than the market": "warn",
  "worse than the market": "bad",
  "worse than benchmark": "bad",
  "loses money after fees": "bad",
};

export function Verdict({ v }: { v: string }) {
  return (
    <span className={`badge ${VERDICT_TONE[v] ?? ""}`}>
      <span className="dot" />
      {v}
    </span>
  );
}

export function Status({ status, label }: { status: "good" | "warn" | "bad" | "info"; label: string }) {
  return (
    <span className={`badge ${status}`}>
      <span className="dot" />
      {label}
    </span>
  );
}

/** "Data as of" indicator: green pulse when fresh, amber when older than `staleHours`. */
export function Freshness({ at, staleHours = 30, label = "Data as of" }: { at: string | null | undefined; staleHours?: number; label?: string }) {
  const hours = at ? (Date.now() - new Date(at).getTime()) / 3.6e6 : Infinity;
  const cls = hours <= staleHours ? "" : hours < staleHours * 3 ? "stale" : "down";
  return (
    <span className="row small muted" style={{ gap: 8 }} title={at ?? ""}>
      <span className={`pulse ${cls}`} aria-hidden="true" />
      {label} {dateTime(at)} · {ago(at)}
    </span>
  );
}

export function Seg<T extends string | number>({ value, options, onChange }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="seg" role="tablist">
      {options.map((o) => (
        <button key={String(o.value)} role="tab" aria-selected={o.value === value} className={o.value === value ? "on" : ""} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

/** Simple sortable table. Columns render their own cells. */
export type Col<R> = { key: string; label: string; num?: boolean; render: (r: R) => ReactNode; sort?: (r: R) => number | string | null };

export function Table<R>({ rows, cols, initialSort, onRow, empty = "Nothing to show yet.", rowKey }: {
  rows: R[]; cols: Col<R>[]; initialSort?: { key: string; desc?: boolean }; onRow?: (r: R) => void; empty?: ReactNode; rowKey: (r: R) => string;
}) {
  const [sort, setSort] = useState(initialSort);
  const col = cols.find((c) => c.key === sort?.key);
  const sorted = col?.sort
    ? [...rows].sort((a, b) => {
        const x = col.sort!(a);
        const y = col.sort!(b);
        if (x === y) return 0;
        if (x === null) return 1;
        if (y === null) return -1;
        return (x < y ? -1 : 1) * (sort?.desc ? -1 : 1);
      })
    : rows;
  if (!rows.length) return <Empty>{empty}</Empty>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {cols.map((c) => (
              <th key={c.key} className={c.num ? "num" : ""} style={{ cursor: c.sort ? "pointer" : undefined }}
                aria-sort={sort?.key === c.key ? (sort.desc ? "descending" : "ascending") : undefined}
                onClick={() => c.sort && setSort({ key: c.key, desc: sort?.key === c.key ? !sort.desc : true })}>
                {c.label}
                {sort?.key === c.key ? (sort.desc ? " ↓" : " ↑") : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => (
            <tr key={rowKey(r)} className={onRow ? "clickable" : ""} onClick={onRow ? () => onRow(r) : undefined}>
              {cols.map((c) => (
                <td key={c.key} className={c.num ? "num" : ""}>{c.render(r)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
