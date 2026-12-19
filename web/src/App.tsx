import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ChevronRight, Ellipsis, Lock, Moon, PanelLeftClose, PanelLeftOpen, RefreshCw, Search, Sun } from "lucide-react";
import { forgetKey, loadFile, loadManifest, rememberedKey, unlock, type Manifest } from "./lib/data";
import type { AllData } from "./lib/types";
import { requestEvolutionRun, requestRefresh, serverStatus, type ServerStatus } from "./lib/api";
import { useStored } from "./lib/hooks";
import { ago, dateTime } from "./lib/format";
import { Logo, Wordmark } from "./components/Logo";
import { CommandPalette, buildCommands } from "./components/CommandPalette";
import { Banner, ErrorBoundary, Skeleton } from "./components/ui";
import { ALL_NAV, NAV, normalize } from "./nav";
import { CommandCenter } from "./pages/CommandCenter";
import { MarketsPage } from "./pages/Markets";
import { PaperPage } from "./pages/Paper";
import { StrategiesPage } from "./pages/Strategies";
import { ResearchPage } from "./pages/Research";
import { LabPage } from "./pages/Lab";
import { AssistantPage } from "./pages/Assistant";
import { OpsPage } from "./pages/Ops";
import { EvolutionPage } from "./pages/Evolution";
import { MonitorPage } from "./pages/Monitor";

function parseHash() {
  const raw = window.location.hash.replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");
  return { route: normalize(decodeURIComponent(path).replace(/\/$/, "")), query: new URLSearchParams(query) };
}

function useRoute() {
  const [r, setR] = useState(parseHash);
  useEffect(() => {
    const on = () => {
      setR(parseHash());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return r;
}

function useTheme() {
  const [theme, setTheme] = useStored<string>("apex.theme", window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#07090c" : "#f4f6f8");
  }, [theme]);
  return [theme, setTheme] as const;
}

const REFRESH_MS = 5 * 60 * 1000;
const FILES = ["markets", "paper", "research", "backtest_inputs", "system"] as const;

export default function App() {
  const { route, query } = useRoute();
  const [theme, setTheme] = useTheme();
  const [collapsed, setCollapsed] = useStored("apex.sidebar.collapsed", false);
  const [manifest, setManifest] = useState<Manifest | null | undefined>(undefined);
  const [data, setData] = useState<AllData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [locked, setLocked] = useState(false);
  const [palette, setPalette] = useState(false);
  const [sheet, setSheet] = useState(false);
  const [server, setServer] = useState<ServerStatus | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const m = await loadManifest();
      setManifest(m);
      if (!m) return;
      const key = m.encrypted ? rememberedKey() : null;
      if (m.encrypted && !key) return setLocked(true);
      const [markets, paper, research, backtest, system] = await Promise.all(FILES.map((f) => loadFile<any>(f, key)));
      // Optional: written by the Evolution Engine, missing until its first cycle.
      const evolution = await loadFile<any>("evolution", key).catch((e) => { if (String(e).includes("OperationError")) throw e; return null; });
      setData({ markets, paper, research, backtest, system, evolution });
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
    serverStatus().then(setServer);
    // New data lands once a day; check every 5 minutes and whenever the tab comes back.
    const t = setInterval(() => { load(); serverStatus().then(setServer); }, REFRESH_MS);
    const vis = () => document.visibilityState === "visible" && load();
    document.addEventListener("visibilitychange", vis);
    return () => {
      clearInterval(t);
      document.removeEventListener("visibilitychange", vis);
    };
  }, [load]);

  // While a manual refresh runs, poll the server and reload the data when it finishes.
  useEffect(() => {
    if (!server?.refresh.running) return;
    const t = setInterval(async () => {
      const s = await serverStatus();
      setServer(s);
      if (s && !s.refresh.running) {
        await load();
        setToast(s.refresh.last_exit === 0 ? "Refresh finished. Data updated." : "Refresh finished with errors. See Operations.");
      }
    }, 4000);
    return () => clearInterval(t);
  }, [server?.refresh.running, load]);

  // Same for a research cycle started from the Evolution page.
  useEffect(() => {
    if (!server?.evolution?.running) return;
    const t = setInterval(async () => {
      const s = await serverStatus();
      setServer(s);
      if (s && !s.evolution?.running) {
        await load();
        setToast(s.evolution?.last_exit === 0 ? "Research cycle finished. Evolution page updated." : "Research cycle finished with errors. See its Diagnostics tab and logs/evolution.log.");
      }
    }, 4000);
    return () => clearInterval(t);
  }, [server?.evolution?.running, load]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((p) => !p);
      } else if (e.key === "/" && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement)) {
        e.preventDefault();
        setPalette(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 6000);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => setSheet(false), [route]);

  const toggleTheme = useCallback(() => setTheme(theme === "dark" ? "light" : "dark"), [theme, setTheme]);
  const commands = useMemo(
    () => (data ? buildCommands(data, { toggleTheme, toggleSidebar: () => setCollapsed((c) => !c), reload: load, theme }) : []),
    [data, toggleTheme, setCollapsed, load, theme],
  );

  if (manifest === null) {
    return (
      <Centered>
        <h1>No data exported yet</h1>
        <p className="muted">Run <code>python src/pipeline.py</code> from the repo root to build the data files, then reload this page.</p>
      </Centered>
    );
  }
  if (locked) return <LockScreen onUnlocked={load} />;
  if (error) {
    return (
      <Centered>
        <h1>Could not load data</h1>
        <Banner tone="bad">{error}</Banner>
        <button className="btn" onClick={load}>Try again</button>
      </Centered>
    );
  }

  const [section, sub, ...rest] = route.split("/");
  const navItem = ALL_NAV.find((n) => n.match(route));
  let page: ReactNode = null;
  if (data) {
    if (section === "markets") page = <MarketsPage data={data} tab={sub || "all"} arg={rest.join("/")} query={query} />;
    else if (section === "paper") page = <PaperPage data={data} sub={sub} arg={rest[0]} />;
    else if (section === "strategies") page = <StrategiesPage data={data} id={sub} />;
    else if (section === "research") page = <ResearchPage data={data} focus={sub} />;
    else if (section === "lab") page = <LabPage data={data} tab={sub || "etf"} />;
    else if (section === "assistant") page = <AssistantPage data={data} q={sub} />;
    else if (section === "evolution") page = <EvolutionPage data={data} tab={sub} server={server} onRun={startEvolution} />;
    else if (section === "live") page = <MonitorPage />;
    else if (section === "ops") page = <OpsPage data={data} server={server} onRefresh={startRefresh} />;
    else page = <CommandCenter data={data} />;
  }

  async function startRefresh() {
    try {
      const r = await requestRefresh();
      setToast(r.message);
      setServer(await serverStatus());
    } catch (e) {
      setToast(`Refresh failed: ${String(e)}`);
    }
  }

  async function startEvolution() {
    try {
      const r = await requestEvolutionRun();
      setToast(r.message);
      setServer(await serverStatus());
    } catch (e) {
      setToast(`Could not start the research cycle: ${String(e)}`);
    }
  }

  const health = data?.system.status;
  const canRefresh = !!server?.refresh.allowed;
  return (
    <div className={`app ${collapsed ? "collapsed" : ""}`}>
      <aside className="sidebar" aria-label="Main navigation">
        <a className="brand" href="#/" aria-label="APEX home"><Logo /><Wordmark /></a>
        <NavLinks route={route} />
        <div className="sidebar-foot">
          <div className="sim-note">Simulated paper trading only. No brokerage connection, no real orders.</div>
          <button className="collapse-btn" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}<span>Collapse</span>
          </button>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <a href="#/" className="mobile-only" aria-label="APEX home" style={{ display: "flex" }}><Logo size={28} /></a>
          <div className="crumbs">
            <span className="hide-mobile">APEX</span>
            <ChevronRight className="hide-mobile" />
            <b>{navItem?.label ?? "Command Center"}</b>
          </div>
          <button className="search-trigger" onClick={() => setPalette(true)} aria-label="Search and commands (Ctrl+K)">
            <Search /><span className="st-text">Search markets, strategies, trades…</span><kbd>Ctrl K</kbd>
          </button>
          {data && (
            <a href="#/ops" className="chip hide-mobile" title={`Last successful collection ${dateTime(data.system.last_successful_collection)}. Daily snapshot, not a live feed.`}>
              <span className={`status-dot ${health === "ok" ? "" : "warn"}`} aria-hidden="true" />
              Snapshot · {ago(data.system.last_successful_collection)}
            </a>
          )}
          {canRefresh && (
            <button className={`icon-btn ${server?.refresh.running ? "spin" : ""}`} onClick={startRefresh} disabled={server?.refresh.running}
              title={server?.refresh.running ? "Collecting fresh data…" : "Collect fresh data now (runs the daily pipeline)"} aria-label="Collect fresh data now">
              <RefreshCw />
            </button>
          )}
          <button className="icon-btn" onClick={toggleTheme} aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"} title="Toggle light/dark">
            {theme === "dark" ? <Sun /> : <Moon />}
          </button>
          {manifest?.encrypted && (
            <button className="icon-btn" onClick={() => { forgetKey(); setData(null); setLocked(true); }} aria-label="Lock" title="Forget the key on this device"><Lock /></button>
          )}
        </header>
        <main className="main" key={route} id="main">
          {data ? <ErrorBoundary resetKey={route}>{page}</ErrorBoundary> : <LoadingPage />}
        </main>
      </div>

      <nav className="bottom-nav" aria-label="Main navigation">
        {ALL_NAV.filter((n) => n.mobile).map((n) => (
          <a key={n.id} href={`#/${n.id}`} className={n.match(route) ? "on" : ""} aria-current={n.match(route) ? "page" : undefined}>{n.icon}{n.mobile}</a>
        ))}
        <button onClick={() => setSheet(true)} className={sheet ? "on" : ""} aria-label="More pages"><Ellipsis />More</button>
      </nav>
      {sheet && (
        <>
          <div className="scrim" onClick={() => setSheet(false)} />
          <div className="sheet" role="dialog" aria-label="All pages">
            <div className="grabber" />
            <NavLinks route={route} />
            <div className="row" style={{ padding: "10px 6px 0" }}>
              <button className="btn" onClick={() => { setSheet(false); setPalette(true); }}><Search />Search</button>
              <button className="btn" onClick={toggleTheme}>{theme === "dark" ? <Sun /> : <Moon />}{theme === "dark" ? "Light mode" : "Dark mode"}</button>
            </div>
          </div>
        </>
      )}
      <CommandPalette open={palette} onClose={() => setPalette(false)} commands={commands} />
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}

function NavLinks({ route }: { route: string }) {
  return (
    <>
      {NAV.map((g, gi) => (
        <nav className="nav" key={g.group} aria-label={g.group}>
          {gi > 0 && <div className="nav-group-sep" />}
          <div className="nav-group">{g.group}</div>
          {g.items.map((it) => {
            const active = it.match(route);
            return (
              <a key={it.id} href={`#/${it.id}`} className={active ? "active" : ""} aria-current={active ? "page" : undefined} title={it.label}>
                {it.icon}<span>{it.label}</span>
              </a>
            );
          })}
        </nav>
      ))}
    </>
  );
}

function LoadingPage() {
  return (
    <div className="stack" aria-busy="true" aria-label="Loading research data">
      <Skeleton h={28} w={260} />
      <Skeleton h={180} />
      <div className="grid cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} h={88} />)}</div>
      <Skeleton h={260} />
    </div>
  );
}

function Centered({ children }: { children: ReactNode }) {
  return (
    <div className="center-screen">
      <div className="card">
        <div className="brand" style={{ padding: 0 }}><Logo /><Wordmark /></div>
        {children}
      </div>
    </div>
  );
}

function LockScreen({ onUnlocked }: { onUnlocked: () => void }) {
  const [pw, setPw] = useState("");
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="center-screen">
      <form className="card" onSubmit={async (e) => {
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
      }}>
        <div className="brand" style={{ padding: 0 }}><Logo /><Wordmark sub="Encrypted data files" /></div>
        <p className="muted small">These data files were exported encrypted. Enter the export passphrase to decrypt them in this browser. Access to the site itself should be protected by a real login in front of it.</p>
        <label className="field">Passphrase<input type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} autoFocus /></label>
        <label className="check"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />Remember on this device</label>
        {err && <div className="neg small">{err}</div>}
        <button className="btn primary" disabled={!pw || busy}>{busy ? "Decrypting…" : "Unlock"}</button>
      </form>
    </div>
  );
}
