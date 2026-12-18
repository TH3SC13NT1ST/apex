import { Component, useEffect, useMemo, useState, type ErrorInfo, type ReactNode } from "react";
import { AlertTriangle, ArrowDownRight, ArrowUpRight, ChevronDown, ChevronUp, CircleSlash, Info, Search, X } from "lucide-react";
import { ago, dateTime } from "../lib/format";

/* ---------------- layout ---------------- */

export function PageHead({ eyebrow, title, lede, actions }: { eyebrow?: ReactNode; title: ReactNode; lede?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="page-head">
      <div style={{ minWidth: 0 }}>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {lede && <div className="lede">{lede}</div>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </header>
  );
}

export function Card({ title, sub, icon, right, children, foot, flush, className = "", id }: {
  title?: ReactNode; sub?: ReactNode; icon?: ReactNode; right?: ReactNode; children?: ReactNode; foot?: ReactNode; flush?: boolean; className?: string; id?: string;
}) {
  return (
    <section className={`card ${className}`} id={id}>
      {(title || right) && (
        <div className="card-head">
          <div className="card-title">
            {icon}
            {title && <h2>{title}</h2>}
            {sub && <span className="card-sub">{sub}</span>}
          </div>
          {right && <div className="row tight">{right}</div>}
        </div>
      )}
      {children !== undefined && <div className={`card-body ${flush ? "flush" : ""}`}>{children}</div>}
      {foot && <div className="card-foot">{foot}</div>}
    </section>
  );
}

/* ---------------- numbers ---------------- */

export type Tone = "pos" | "neg" | null;
export const toneOf = (v: number | null | undefined): Tone => (v === null || v === undefined || Number.isNaN(v) || Math.abs(v) < 1e-9 ? null : v > 0 ? "pos" : "neg");

export function Metric({ label, value, note, tone, icon, sm, title }: {
  label: ReactNode; value: ReactNode; note?: ReactNode; tone?: Tone; icon?: ReactNode; sm?: boolean; title?: string;
}) {
  return (
    <div className={`metric ${sm ? "sm" : ""}`} title={title}>
      <div className="metric-label">{icon}{label}</div>
      <div className={`metric-value ${tone ?? ""}`}>{value}</div>
      {note !== undefined && note !== null && <div className="metric-note">{note}</div>}
    </div>
  );
}

/** A signed change with an arrow; color carries direction, and so do the sign and the arrow. */
export function Delta({ value, text, pill }: { value: number | null | undefined; text: ReactNode; pill?: boolean }) {
  const t = toneOf(value);
  return (
    <span className={`delta ${t ?? "zero"} ${pill ? "pill" : ""}`}>
      {t === "pos" && <ArrowUpRight aria-hidden="true" />}
      {t === "neg" && <ArrowDownRight aria-hidden="true" />}
      {text}
    </span>
  );
}

/* ---------------- labels ---------------- */

export type StatusTone = "good" | "warn" | "bad" | "info" | "accent" | "none";
export function Status({ status, label, title }: { status: StatusTone; label: ReactNode; title?: string }) {
  return (
    <span className={`badge ${status === "none" ? "" : status}`} title={title}>
      <span className="dot" />
      {label}
    </span>
  );
}

const VERDICT_TONE: Record<string, StatusTone> = {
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
export const verdictTone = (v: string): StatusTone => VERDICT_TONE[v] ?? "info";

export function Verdict({ v }: { v: string }) {
  return <Status status={verdictTone(v)} label={v} />;
}

export type DataKind = "snapshot" | "market" | "model" | "backtest" | "forward" | "sim";
const KIND_TEXT: Record<DataKind, string> = {
  snapshot: "Daily snapshot", market: "Market-implied", model: "Model", backtest: "Backtest", forward: "Forward paper", sim: "Simulated",
};
const KIND_TIP: Record<DataKind, string> = {
  snapshot: "Recorded once a day by the collector. Not a live feed.",
  market: "Derived from Kalshi bid/ask prices: what traders imply, not an APEX forecast.",
  model: "An independent model's output, kept separate from market prices.",
  backtest: "Historical simulation. Never mixed with forward results.",
  forward: "Forward paper trading on prices recorded after the strategy was frozen.",
  sim: "Simulated money only. No brokerage connection exists.",
};
export function DataTag({ kind, text }: { kind: DataKind; text?: string }) {
  return <span className={`tag ${kind}`} title={KIND_TIP[kind]}>{text ?? KIND_TEXT[kind]}</span>;
}

/** Data age. Never says "live": everything here is a recorded snapshot. */
export function Freshness({ at, staleHours = 30, label = "Snapshot" }: { at: string | null | undefined; staleHours?: number; label?: string }) {
  const hours = at ? (Date.now() - new Date(at).getTime()) / 3.6e6 : Infinity;
  const cls = hours <= staleHours ? "" : hours < staleHours * 3 ? "warn" : "bad";
  return (
    <span className="chip" title={`${label} recorded ${dateTime(at)}`}>
      <span className={`status-dot ${cls}`} aria-hidden="true" />
      {label} · {ago(at)}
    </span>
  );
}

export function Banner({ tone, children, icon }: { tone: "bad" | "warn" | "info"; children: ReactNode; icon?: ReactNode }) {
  return (
    <div className={`banner ${tone}`} role={tone === "bad" ? "alert" : undefined}>
      {icon ?? (tone === "info" ? <Info /> : <AlertTriangle />)}
      <div style={{ minWidth: 0 }}>{children}</div>
    </div>
  );
}

/* ---------------- controls ---------------- */

export type SegOption<T> = { value: T; label: ReactNode; disabled?: boolean; dim?: boolean; title?: string };
export function Seg<T extends string | number>({ value, options, onChange, label }: { value: T; options: SegOption<T>[]; onChange: (v: T) => void; label?: string }) {
  return (
    <div className="seg" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={String(o.value)} type="button" role="radio" aria-checked={o.value === value} title={o.title}
          className={`${o.value === value ? "on" : ""} ${o.dim ? "dim" : ""}`} disabled={o.disabled} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export type TabItem = { id: string; label: ReactNode; icon?: ReactNode; count?: number; href?: string };
export function Tabs({ items, active, onChange }: { items: TabItem[]; active: string; onChange?: (id: string) => void }) {
  return (
    <nav className="tabs" aria-label="Sections">
      {items.map((t) =>
        t.href ? (
          <a key={t.id} href={t.href} className={t.id === active ? "on" : ""} aria-current={t.id === active ? "page" : undefined}>
            {t.icon}{t.label}{t.count !== undefined && <span className="count">{t.count}</span>}
          </a>
        ) : (
          <button key={t.id} type="button" className={t.id === active ? "on" : ""} aria-pressed={t.id === active} onClick={() => onChange?.(t.id)}>
            {t.icon}{t.label}{t.count !== undefined && <span className="count">{t.count}</span>}
          </button>
        ),
      )}
    </nav>
  );
}

export function SearchInput({ value, onChange, placeholder = "Search", label }: { value: string; onChange: (v: string) => void; placeholder?: string; label?: string }) {
  return (
    <label className="search-field" style={{ flex: "1 1 200px", maxWidth: 340 }}>
      <Search aria-hidden="true" />
      <span className="sr-only">{label ?? placeholder}</span>
      <input type="search" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

/* ---------------- states ---------------- */

export function Empty({ title, children, icon, boxed }: { title?: ReactNode; children?: ReactNode; icon?: ReactNode; boxed?: boolean }) {
  return (
    <div className={`empty ${boxed ? "boxed" : ""}`}>
      {icon ?? <CircleSlash aria-hidden="true" />}
      {title && <div className="empty-title">{title}</div>}
      {children && <div className="empty-text">{children}</div>}
    </div>
  );
}

export function Skeleton({ h = 16, w = "100%" }: { h?: number; w?: number | string }) {
  return <div className="skeleton" style={{ height: h, width: w }} aria-hidden="true" />;
}

export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("APEX page error", error, info.componentStack);
  }
  componentDidUpdate(prev: { resetKey?: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }
  render() {
    if (this.state.error) {
      return (
        <Card title="This view hit an error">
          <Banner tone="bad">
            <b>{this.state.error.message}</b>
            <div className="small">The data loaded, but this page couldn't display it. Other pages still work, and details are in the browser console.</div>
          </Banner>
          <div style={{ marginTop: 12 }}><button className="btn" onClick={() => this.setState({ error: null })}>Try again</button></div>
        </Card>
      );
    }
    return this.props.children;
  }
}

/* ---------------- overlays ---------------- */

export function Drawer({ open, onClose, title, sub, children, actions }: { open: boolean; onClose: () => void; title: ReactNode; sub?: ReactNode; children: ReactNode; actions?: ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : "Details"}>
        <div className="drawer-head">
          <div style={{ minWidth: 0, flex: 1 }}>
            <h2 style={{ fontSize: 16 }}>{title}</h2>
            {sub && <div className="faint" style={{ marginTop: 4 }}>{sub}</div>}
          </div>
          {actions}
          <button className="icon-btn" onClick={onClose} aria-label="Close" autoFocus><X /></button>
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </>
  );
}

/* ---------------- table ---------------- */

export type Col<R> = {
  key: string;
  label: string;
  num?: boolean;
  render: (r: R) => ReactNode;
  sort?: (r: R) => number | string | null | undefined;
  primary?: boolean; // shown as the card title on phones
  width?: number | string;
};

/** Sortable table with optional text search; on phones each row becomes a labelled card. */
export function Table<R>({ rows, cols, initialSort, onRow, empty = "Nothing to show yet.", rowKey, search, tools, pageSize = 50, selected, scrollY, caption }: {
  rows: R[]; cols: Col<R>[]; initialSort?: { key: string; desc?: boolean }; onRow?: (r: R) => void; empty?: ReactNode;
  rowKey: (r: R) => string; search?: (r: R) => string; tools?: ReactNode; pageSize?: number; selected?: string | null; scrollY?: boolean; caption?: string;
}) {
  const [sort, setSort] = useState(initialSort);
  const [q, setQ] = useState("");
  const [limit, setLimit] = useState(pageSize);
  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return needle && search ? rows.filter((r) => search(r).toLowerCase().includes(needle)) : rows;
  }, [rows, q, search]);
  const col = cols.find((c) => c.key === sort?.key);
  const sorted = useMemo(() => {
    if (!col?.sort) return filtered;
    return [...filtered].sort((a, b) => {
      const x = col.sort!(a);
      const y = col.sort!(b);
      if (x === y) return 0;
      if (x === null || x === undefined) return 1;
      if (y === null || y === undefined) return -1;
      return (x < y ? -1 : 1) * (sort?.desc ? -1 : 1);
    });
  }, [filtered, col, sort]);
  const shown = sorted.slice(0, limit);
  const toggle = (c: Col<R>) => c.sort && setSort({ key: c.key, desc: sort?.key === c.key ? !sort.desc : !!c.num });
  return (
    <div>
      {(search || tools) && (
        <div className="table-tools">
          {search && <SearchInput value={q} onChange={setQ} placeholder="Filter rows" />}
          {tools}
        </div>
      )}
      {!sorted.length ? (
        <Empty>{q ? `No rows match "${q}".` : empty}</Empty>
      ) : (
        <>
          <div className={`table-wrap stack-mobile ${scrollY ? "scroll-y" : ""}`}>
            <table>
              {caption && <caption className="sr-only">{caption}</caption>}
              <thead>
                <tr>
                  {cols.map((c) => (
                    <th key={c.key} className={`${c.num ? "num" : ""} ${c.sort ? "sortable" : ""}`} style={{ width: c.width }}
                      aria-sort={sort?.key === c.key ? (sort.desc ? "descending" : "ascending") : undefined}
                      onClick={() => toggle(c)} tabIndex={c.sort ? 0 : undefined}
                      onKeyDown={(e) => { if (c.sort && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); toggle(c); } }}>
                      {c.label}
                      {c.sort && <span className="sort">{sort?.key === c.key ? (sort.desc ? <ChevronDown size={11} /> : <ChevronUp size={11} />) : ""}</span>}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => {
                  const k = rowKey(r);
                  return (
                    <tr key={k} className={`${onRow ? "clickable" : ""} ${selected === k ? "selected" : ""}`}
                      onClick={onRow ? () => onRow(r) : undefined} tabIndex={onRow ? 0 : undefined}
                      onKeyDown={onRow ? (e) => e.key === "Enter" && onRow(r) : undefined}>
                      {cols.map((c) => (
                        <td key={c.key} data-label={c.label} className={`${c.num ? "num" : ""} ${c.primary ? "primary" : ""}`}>{c.render(r)}</td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {(sorted.length > pageSize || q) && (
            <div className="table-foot">
              <span>{shown.length} of {sorted.length}{q ? " matching" : ""} rows</span>
              {sorted.length > limit && <button className="btn sm" onClick={() => setLimit(limit + pageSize)}>Show {Math.min(pageSize, sorted.length - limit)} more</button>}
            </div>
          )}
        </>
      )}
    </div>
  );
}
