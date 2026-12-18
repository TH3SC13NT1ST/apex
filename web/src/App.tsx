import { useCallback, useEffect, useState, type ReactNode } from "react";
import { forgetKey, loadFile, loadManifest, rememberedKey, unlock, type Manifest } from "./lib/data";
import type { AllData } from "./lib/types";
import { Freshness } from "./components/ui";
import { Overview } from "./pages/Overview";
import { MarketsPage } from "./pages/Markets";
import { EtfPage } from "./pages/Etf";
import { ResearchPage } from "./pages/Research";
import { LabPage } from "./pages/Lab";
import { PaperPage } from "./pages/Paper";
import { FuturePage } from "./pages/Future";
import { SystemPage } from "./pages/System";

const ICONS: Record<string, ReactNode> = {
  overview: <path d="M3 13h4v8H3zM10 8h4v13h-4zM17 3h4v18h-4z" />,
  kalshi: <path d="M4 18 9 12l4 3 7-9M4 4v16h16" fill="none" />,
  cpi: <path d="M5 19 19 5M7 7h.01M17 17h.01M6 6a1 1 0 1 0 2 0 1 1 0 0 0-2 0M16 18a1 1 0 1 0 2 0 1 1 0 0 0-2 0" fill="none" />,
  jobs: <path d="M4 20v-2a4 4 0 0 1 4-4h8a4 4 0 0 1 4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8" fill="none" />,
  fed: <path d="M3 10 12 4l9 6M5 10v8M9 10v8M15 10v8M19 10v8M3 21h18" fill="none" />,
  etf: <path d="M3 17 9 11l4 4 8-8M15 7h6v6" fill="none" />,
  research: <path d="M9 3h6M10 3v6L4 19a1 1 0 0 0 1 2h14a1 1 0 0 0 1-2l-6-10V3" fill="none" />,
  lab: <path d="M4 6h16M4 12h10M4 18h6M18 14v6M15 17h6" fill="none" />,
  paper: <path d="M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h7" fill="none" />,
  future: <path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1" fill="none" />,
  system: <path d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M4 12h2M18 12h2M12 4v2M12 18v2" fill="none" />,
};

const NAV: { group: string; items: { id: string; label: string; icon: string }[] }[] = [
  { group: "Monitor", items: [{ id: "", label: "Overview", icon: "overview" }, { id: "paper", label: "Paper trading", icon: "paper" }] },
  {
    group: "Markets",
    items: [
      { id: "markets/cpi", label: "CPI & inflation", icon: "cpi" },
      { id: "markets/jobs", label: "Jobs & payrolls", icon: "jobs" },
      { id: "markets/fed", label: "Fed interest rates", icon: "fed" },
      { id: "markets/all", label: "All Kalshi markets", icon: "kalshi" },
      { id: "etf", label: "ETF trend", icon: "etf" },
      { id: "future", label: "Stocks & crypto", icon: "future" },
    ],
  },
  { group: "Research", items: [{ id: "research", label: "Experiments", icon: "research" }, { id: "lab", label: "Backtest lab", icon: "lab" }] },
  { group: "Operations", items: [{ id: "system", label: "System health", icon: "system" }] },
];

function useRoute() {
  const get = () => window.location.hash.replace(/^#\/?/, "");
  const [route, setRoute] = useState(get);
  useEffect(() => {
    const on = () => {
      setRoute(get());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

function useTheme() {
  const [theme, setTheme] = useState<string>(() => localStorage.getItem("apex.theme") ?? "dark");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("apex.theme", theme);
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#0b0f14" : "#f5f7f9");
  }, [theme]);
  return [theme, setTheme] as const;
}

const REFRESH_MS = 5 * 60 * 1000;

export default function App() {
  const route = useRoute();
  const [theme, setTheme] = useTheme();
  const [manifest, setManifest] = useState<Manifest | null | undefined>(undefined);
  const [data, setData] = useState<AllData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [locked, setLocked] = useState(false);
  const [menu, setMenu] = useState(false);

  const load = useCallback(async () => {
    try {
      const m = await loadManifest();
      setManifest(m);
      if (!m) return;
      const key = m.encrypted ? rememberedKey() : null;
      if (m.encrypted && !key) {
        setLocked(true);
        return;
      }
      const [markets, paper, research, backtest, system] = await Promise.all(
        ["markets", "paper", "research", "backtest_inputs", "system"].map((f) => loadFile<any>(f, key)),
      );
      setData({ markets, paper, research, backtest, system });
      setLocked(false);
      setError(null);
    } catch (e) {
      if (String(e).includes("OperationError") || String(e).includes("locked")) {
        forgetKey();
        setLocked(true);
      } else setError(String(e));
    }
  }, []);

  useEffect(() => {
    load();
    // New data lands once a day; check every 5 minutes (and when the tab comes back) so the page updates itself.
    const t = setInterval(load, REFRESH_MS);
    const vis = () => document.visibilityState === "visible" && load();
    document.addEventListener("visibilitychange", vis);
    return () => {
      clearInterval(t);
      document.removeEventListener("visibilitychange", vis);
    };
  }, [load]);

  if (manifest === null) {
    return (
      <div className="lock">
        <div className="card">
          <h1>No data exported yet</h1>
          <p className="muted">Run <code>python src/pipeline.py</code> from the repo root to build the data files, then reload.</p>
        </div>
      </div>
    );
  }
  if (locked) return <LockScreen onUnlocked={load} />;
  if (error) {
    return (
      <div className="lock">
        <div className="card">
          <h1>Could not load data</h1>
          <p className="muted">{error}</p>
          <button className="btn" onClick={load}>Try again</button>
        </div>
      </div>
    );
  }
  if (!data) return <div className="lock"><span className="muted">Loading research data…</span></div>;

  const [section, sub] = route.split("/");
  let page: ReactNode;
  if (section === "markets") page = <MarketsPage data={data} tab={sub || "cpi"} />;
  else if (section === "etf") page = <EtfPage data={data} />;
  else if (section === "research") page = <ResearchPage data={data} focus={sub} />;
  else if (section === "lab") page = <LabPage data={data} />;
  else if (section === "paper") page = <PaperPage data={data} focus={sub} />;
  else if (section === "future") page = <FuturePage />;
  else if (section === "system") page = <SystemPage data={data} />;
  else page = <Overview data={data} />;

  const health = data.system.status;
  return (
    <div className="app">
      <button className="menu-btn" onClick={() => setMenu(true)} aria-label="Open navigation">
        <svg width="18" height="18" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2"><path d="M4 6h16M4 12h16M4 18h16" /></svg>
        APEX
        <span className="spacer" />
        <span className={`pulse ${health === "ok" ? "" : "stale"}`} />
      </button>
      {menu && <div className="scrim" onClick={() => setMenu(false)} />}
      <aside className={`sidebar ${menu ? "open" : ""}`} onClick={() => setMenu(false)}>
        <div className="brand">
          <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
            <rect width="32" height="32" rx="8" fill="var(--surface-3)" />
            <path d="M6 24 L13 10 L18 18 L21 13 L26 24" fill="none" stroke="var(--accent)" strokeWidth="2.6" strokeLinejoin="round" strokeLinecap="round" />
          </svg>
          <div>
            <div className="brand-name">APEX</div>
            <div className="brand-sub">Quant research desk</div>
          </div>
        </div>
        {NAV.map((g) => (
          <nav className="nav" key={g.group} aria-label={g.group}>
            <div className="nav-group">{g.group}</div>
            {g.items.map((it) => {
              const active = it.id === "" ? route === "" : route === it.id || route.startsWith(it.id + "/");
              return (
                <a key={it.id} href={`#/${it.id}`} className={active ? "active" : ""} aria-current={active ? "page" : undefined}>
                  <svg viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" fill="currentColor">{ICONS[it.icon]}</svg>
                  {it.label}
                </a>
              );
            })}
          </nav>
        ))}
        <div className="sidebar-foot">
          <Freshness at={data.system.last_successful_collection} label="Kalshi data" />
          <span>Paper trading only. No real orders, no brokerage connection.</span>
          <div className="row">
            <button className="btn" onClick={(e) => { e.stopPropagation(); setTheme(theme === "dark" ? "light" : "dark"); }}>
              {theme === "dark" ? "Light mode" : "Dark mode"}
            </button>
            {manifest?.encrypted && (
              <button className="btn" onClick={() => { forgetKey(); setData(null); setLocked(true); }}>Lock</button>
            )}
          </div>
        </div>
      </aside>
      <main className="main">{page}</main>
    </div>
  );
}

function LockScreen({ onUnlocked }: { onUnlocked: () => void }) {
  const [pw, setPw] = useState("");
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="lock">
      <form
        className="card"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr(null);
          try {
            await unlock(pw, remember);
            onUnlocked();
          } catch {
            setErr("That passphrase didn't decrypt the data.");
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="brand" style={{ padding: 0 }}>
          <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
            <rect width="32" height="32" rx="8" fill="var(--surface-3)" />
            <path d="M6 24 L13 10 L18 18 L21 13 L26 24" fill="none" stroke="var(--accent)" strokeWidth="2.6" strokeLinejoin="round" strokeLinecap="round" />
          </svg>
          <div>
            <div className="brand-name">APEX</div>
            <div className="brand-sub">Private research data</div>
          </div>
        </div>
        <p className="muted small">The data on this site is encrypted. Enter the passphrase to decrypt it in this browser; it is never sent anywhere.</p>
        <label className="field">
          Passphrase
          <input type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} autoFocus />
        </label>
        <label className="check">
          <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
          Remember on this device
        </label>
        {err && <div className="down small">{err}</div>}
        <button className="btn primary" disabled={!pw || busy}>{busy ? "Decrypting…" : "Unlock"}</button>
      </form>
    </div>
  );
}
