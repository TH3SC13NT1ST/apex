// The optional local server API (src/serve.py). On a static host these calls fail and the
// dashboard simply hides the manual refresh button.

export type ServerStatus = {
  app: "apex"; time: string;
  refresh: RunnerState;
  evolution?: RunnerState | null;
};

export type RunnerState = { running: boolean; last_started: string | null; last_finished: string | null; last_exit: number | null; allowed: boolean; min_gap_seconds: number };

export async function serverStatus(): Promise<ServerStatus | null> {
  try {
    const r = await fetch("./api/status", { cache: "no-store" });
    if (!r.ok) return null;
    const j = await r.json();
    return j && j.app === "apex" ? (j as ServerStatus) : null;
  } catch {
    return null;
  }
}

export async function requestRefresh(path = "./api/refresh"): Promise<{ started: boolean; message: string }> {
  const r = await fetch(path, { method: "POST", headers: { "X-APEX-Request": "1" } });
  const j = await r.json().catch(() => ({}));
  return { started: !!j.started, message: j.message ?? j.error ?? `HTTP ${r.status}` };
}

export const requestEvolutionRun = () => requestRefresh("./api/evolution/run");
