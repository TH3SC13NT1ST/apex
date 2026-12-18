/** The APEX mark: an open "A" whose crossbar is a rising price tick, on a charcoal tile. */
export function Logo({ size = 30, tile = true }: { size?: number; tile?: boolean }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" style={{ flex: "none" }}>
      {tile && <rect width="32" height="32" rx="8" fill="var(--surface-3)" />}
      {tile && <rect x="0.5" y="0.5" width="31" height="31" rx="7.5" fill="none" stroke="var(--border-strong)" />}
      <path d="M7.5 24.5 L16 7.5 L24.5 24.5" fill="none" stroke="var(--text-primary)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M10.6 19.6 L14.2 19.6 L16.6 16.4 L21.4 16.4" fill="none" stroke="var(--accent)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="21.4" cy="16.4" r="1.7" fill="var(--accent)" />
    </svg>
  );
}

export function Wordmark({ sub = "Quant research platform" }: { sub?: string }) {
  return (
    <div className="brand-word">
      <span className="brand-name">APEX</span>
      <span className="brand-sub">{sub}</span>
    </div>
  );
}
