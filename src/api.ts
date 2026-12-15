import { invoke } from "@tauri-apps/api/core";
import type { SearchItem, LaunchResult, PlanResponse, ExecuteResponse, WebSuggestion, DocumentInfo, ActiveFileContext } from "./types";

const BASE = "http://127.0.0.1:8000";
let apiKey = "";
let apiKeyPromise: Promise<string> | null = null;

export function setApiKey(key: string) {
  if (key) {
    apiKey = key;
  }
}

async function ensureApiKey(): Promise<string> {
  if (apiKey) return apiKey;
  if (!apiKeyPromise) {
    apiKeyPromise = (async () => {
      try {
        const k = await invoke<string>("get_api_key");
        if (k) {
          apiKey = k;
          return k;
        }
      } catch {
        // Running outside Tauri (e.g. plain Vite browser dev)
      }
      return apiKey;
    })().finally(() => {
      apiKeyPromise = null;
    });
  }
  return apiKeyPromise;
}

async function headers(): Promise<Record<string, string>> {
  const key = await ensureApiKey();
  return { "Content-Type": "application/json", "X-API-Key": key };
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      /* keep statusText */
    }
    throw new Error(String(detail));
  }
  return res.json() as Promise<T>;
}

export async function health(): Promise<boolean> {
  try {
    const r = await fetch(`${BASE}/health`, { signal: AbortSignal.timeout(2500) });
    return r.ok;
  } catch {
    return false;
  }
}

export async function warmBackend(): Promise<void> {
  try {
    // Lightweight readiness check only; SearchService warms asynchronously inside backend Stage B
    fetch(`${BASE}/health`, { signal: AbortSignal.timeout(1500) }).catch(() => {});
  } catch {
    /* ignore background warming errors */
  }
}

export async function routeQuery(text: string, signal?: AbortSignal): Promise<string> {
  const r = await fetch(`${BASE}/omega/router`, {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify({ text }),
    signal: signal ?? AbortSignal.timeout(3000),
  });
  const data = await handle<{ mode: string }>(r);
  return data.mode;
}

export async function search(q: string, cat = "all", signal?: AbortSignal): Promise<SearchItem[]> {
  const r = await fetch(
    `${BASE}/omega/search?q=${encodeURIComponent(q)}&cat=${encodeURIComponent(cat)}`,
    { headers: await headers(), signal: signal ?? AbortSignal.timeout(10000) },
  );
  const data = await handle<{ results: SearchItem[] }>(r);
  return data.results;
}

export async function fetchSuggestions(q: string, limit = 6, signal?: AbortSignal): Promise<WebSuggestion[]> {
  try {
    const r = await fetch(
      `${BASE}/omega/suggestions?q=${encodeURIComponent(q)}&limit=${limit}`,
      { headers: await headers(), signal: signal ?? AbortSignal.timeout(3000) },
    );
    if (!r.ok) return [];
    const data = await r.json();
    if (!Array.isArray(data.suggestions)) return [];
    return data.suggestions.map((item: any) => {
      if (typeof item === "string") {
        return { type: "search", title: item, query: item };
      }
      return {
        type: item.type ?? "search",
        title: item.title ?? item.query ?? "",
        url: item.url,
        domain: item.domain,
        query: item.query ?? item.title ?? "",
        sub: item.sub,
        is_strong_match: Boolean(item.is_strong_match),
        visit_count: item.visit_count,
        path: item.path,
        command: item.command,
        target: item.target,
        id: item.id,
        icon: item.icon,
      };
    });
  } catch {
    return [];
  }
}

export async function launchItem(item: SearchItem): Promise<LaunchResult> {
  const r = await fetch(`${BASE}/omega/launch`, {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify(item),
    signal: AbortSignal.timeout(10000),
  });
  return handle<LaunchResult>(r);
}

export async function planAction(text: string): Promise<PlanResponse> {
  const r = await fetch(`${BASE}/omega/plan`, {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify({ text }),
    signal: AbortSignal.timeout(20000),
  });
  return handle<PlanResponse>(r);
}

export async function executeAction(text: string, confirmed: boolean): Promise<ExecuteResponse> {
  const r = await fetch(`${BASE}/omega/execute`, {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify({ text, confirmed }),
    signal: AbortSignal.timeout(60000),
  });
  return handle<ExecuteResponse>(r);
}

export async function fetchContext(): Promise<string> {
  try {
    const r = await fetch(`${BASE}/context`, {
      headers: await headers(),
      signal: AbortSignal.timeout(4000),
    });
    const data = await handle<{ context?: string }>(r);
    return (data.context ?? "").split("\n").slice(0, 2).join(" · ").slice(0, 160);
  } catch {
    return "";
  }
}

/**
 * Stream a chat completion from POST /chat/stream (SSE lines via fetch —
 * EventSource cannot POST). Calls onToken for each token, resolves with
 * the full text.
 */
export async function streamChat(
  message: string,
  onToken: (t: string) => void,
): Promise<string> {
  const res = await fetch(`${BASE}/chat/stream`, {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify({ message, use_context: true }),
    signal: AbortSignal.timeout(120000),
  });
  if (!res.ok || !res.body) throw new Error(`Stream error (${res.status})`);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let full = "";

  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      if (!line.startsWith("data: ")) continue;
      const data = line.slice(6);
      if (data === "[DONE]") return full;
      if (data.startsWith("[ERROR]")) throw new Error(data.slice(7));
      full += data;
      onToken(data);
    }
  }
  return full;
}

export interface DocumentStreamEvent {
  type: "status" | "token" | "done" | "error";
  stage?: string;
  label?: string;
  token?: string;
  full_text?: string;
  error?: string;
}

export async function streamDocumentAnalysis(
  path: string,
  action: "analyze" | "summarize" | "explain" | "ask",
  query: string,
  onStatus: (stage: string, label: string) => void,
  onToken: (t: string) => void,
  history?: Array<{ role: string; content: string }>,
): Promise<string> {
  const res = await fetch(`${BASE}/omega/document/stream`, {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify({ path, action, query, history }),
    signal: AbortSignal.timeout(180000),
  });
  if (!res.ok || !res.body) throw new Error(`Document analysis request failed (${res.status})`);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let full = "";

  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const rawLine of lines) {
      const line = rawLine.replace(/\r$/, "");
      if (!line.startsWith("data:")) continue;
      const raw = line.slice(5).trim();
      if (!raw) continue;

      let ev: DocumentStreamEvent;
      try {
        ev = JSON.parse(raw);
      } catch {
        // Ignore malformed partial SSE keepalive lines cleanly
        continue;
      }

      if (ev.type === "status" && ev.stage && ev.label) {
        onStatus(ev.stage, ev.label);
      } else if (ev.type === "token" && ev.token) {
        full += ev.token;
        onToken(ev.token);
      } else if (ev.type === "done") {
        const result = (ev.full_text || full).trim();
        if (!result) {
          throw new Error("Document analysis produced no output. Please check Ollama and retry.");
        }
        return ev.full_text || full;
      } else if (ev.type === "error") {
        throw new Error(ev.error || "Document analysis failed");
      }
    }
  }

  if (!full.trim()) {
    throw new Error("Document analysis stream ended without output. Please verify Ollama is running and retry.");
  }
  return full;
}

export async function pickNativeFile(): Promise<{ cancelled: boolean; path: string; name: string; ext?: string; size_bytes?: number }> {
  const r = await fetch(`${BASE}/omega/document/pick`, {
    method: "POST",
    headers: await headers(),
    signal: AbortSignal.timeout(120000),
  });
  return handle(r);
}

export async function fetchDocumentInfo(path: string): Promise<DocumentInfo> {
  const r = await fetch(`${BASE}/omega/document/info?path=${encodeURIComponent(path)}`, {
    headers: await headers(),
    signal: AbortSignal.timeout(10000),
  });
  return handle<DocumentInfo>(r);
}

export async function fetchRecentDocuments(): Promise<Array<{ path: string; name: string; ext: string; size_bytes: number }>> {
  try {
    const r = await fetch(`${BASE}/omega/document/recent?limit=8`, {
      headers: await headers(),
      signal: AbortSignal.timeout(5000),
    });
    const data = await handle<{ documents: Array<{ path: string; name: string; ext: string; size_bytes: number }> }>(r);
    return data.documents || [];
  } catch {
    return [];
  }
}

// ─── Workspace API ───────────────────────────────────────────────

export interface BrowserTabItem {
  index: number;
  title: string;
  url?: string | null;
  active?: boolean;
}

export interface WorkspaceAppItem {
  id?: number;
  app_name: string;
  executable_path: string;
  target?: string;
  launch_order?: number;
  args?: string;
  cwd?: string;
  state?: "normal" | "maximized" | "minimized" | string;
  rect?: [number, number, number, number] | null;
  monitor?: string;
  is_restorable?: boolean;
  browser?: string;
  tabs?: BrowserTabItem[];
  active_tab_index?: number;
}

export interface WorkspaceSummary {
  name: string;
  description?: string;
  category?: string;
  app_count: number;
  apps: string[];
  app_details?: WorkspaceAppItem[];
  is_restorable: boolean;
  missing_apps?: string[];
  has_snapshot?: boolean;
  last_snapshot_at?: string;
  created_at?: string;
  updated_at?: string;
}

export interface WorkspaceDetail extends WorkspaceSummary {
  apps: any[];
  app_details: WorkspaceAppItem[];
  snapshot?: any;
}

export interface DesktopWindowItem {
  app: string;
  title: string;
  exe: string;
  target: string;
  args?: string;
  cwd?: string;
  rect?: [number, number, number, number];
  width?: number;
  height?: number;
  state?: string;
  hwnd?: number;
  monitor?: string;
  monitor_rect?: any;
  is_restorable?: boolean;
  unreliable_reason?: string | null;
  browser?: string;
  tabs?: BrowserTabItem[];
  active_tab_index?: number;
}

export async function listWorkspacesApi(): Promise<{ workspaces: WorkspaceSummary[]; total: number }> {
  const r = await fetch(`${BASE}/workspaces/`, {
    headers: await headers(),
    signal: AbortSignal.timeout(6000),
  });
  return handle(r);
}

export async function getWorkspaceDetailsApi(name: string): Promise<WorkspaceDetail> {
  const r = await fetch(`${BASE}/workspaces/${encodeURIComponent(name)}`, {
    headers: await headers(),
    signal: AbortSignal.timeout(6000),
  });
  return handle<WorkspaceDetail>(r);
}

export async function fetchDesktopStateApi(): Promise<{ windows: DesktopWindowItem[]; total: number }> {
  const r = await fetch(`${BASE}/workspaces/desktop-state`, {
    headers: await headers(),
    signal: AbortSignal.timeout(6000),
  });
  return handle(r);
}

export async function captureWorkspaceApi(
  name: string,
  description?: string,
  windows?: DesktopWindowItem[],
  overwrite = true,
  category?: string
): Promise<any> {
  const r = await fetch(`${BASE}/workspaces/capture`, {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify({ name, description, category, windows, overwrite }),
    signal: AbortSignal.timeout(12000),
  });
  return handle(r);
}

export async function createWorkspaceApi(
  name: string,
  description?: string,
  apps?: any[],
  category?: string
): Promise<any> {
  const r = await fetch(`${BASE}/workspaces/`, {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify({ name, description, category, apps }),
    signal: AbortSignal.timeout(12000),
  });
  return handle(r);
}

export async function editWorkspaceApi(
  name: string,
  data: {
    new_name?: string;
    description?: string;
    category?: string;
    apps?: any[];
  }
): Promise<any> {
  const r = await fetch(`${BASE}/workspaces/${encodeURIComponent(name)}`, {
    method: "PUT",
    headers: await headers(),
    body: JSON.stringify(data),
    signal: AbortSignal.timeout(12000),
  });
  return handle(r);
}

export async function deleteWorkspaceApi(name: string): Promise<any> {
  const r = await fetch(`${BASE}/workspaces/${encodeURIComponent(name)}`, {
    method: "DELETE",
    headers: await headers(),
    signal: AbortSignal.timeout(6000),
  });
  return handle(r);
}

export async function duplicateWorkspaceApi(name: string, new_name: string): Promise<any> {
  const r = await fetch(`${BASE}/workspaces/${encodeURIComponent(name)}/duplicate`, {
    method: "POST",
    headers: await headers(),
    body: JSON.stringify({ new_name }),
    signal: AbortSignal.timeout(12000),
  });
  return handle(r);
}

export async function restoreWorkspaceApi(name: string): Promise<any> {
  const r = await fetch(`${BASE}/workspaces/${encodeURIComponent(name)}/restore`, {
    method: "POST",
    headers: await headers(),
    signal: AbortSignal.timeout(20000),
  });
  return handle(r);
}

export interface OllamaStatus {
  status: "ready" | "not_installed" | "not_running" | "model_missing";
  installed: boolean;
  running: boolean;
  model: string;
  model_available: boolean;
  available_models: string[];
  message: string;
  instructions: string;
}

export async function fetchOllamaStatus(): Promise<OllamaStatus | null> {
  try {
    const r = await fetch(`${BASE}/omega/ai/status`, {
      headers: await headers(),
      signal: AbortSignal.timeout(2000),
    });
    if (!r.ok) return null;
    return (await r.json()) as OllamaStatus;
  } catch {
    return null;
  }
}
