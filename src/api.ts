import type { SearchItem, LaunchResult, PlanResponse, ExecuteResponse, WebSuggestion } from "./types";

const BASE = "http://127.0.0.1:8000";
let apiKey = "jarvis-dev-key-change-in-production";

export function setApiKey(key: string) {
  if (key) apiKey = key;
}

function headers(): Record<string, string> {
  return { "Content-Type": "application/json", "X-API-Key": apiKey };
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
    fetch(`${BASE}/health`, { signal: AbortSignal.timeout(1500) }).catch(() => {});
    fetch(`${BASE}/omega/router`, {
      method: "POST",
      headers: headers(),
      body: JSON.stringify({ text: "a" }),
      signal: AbortSignal.timeout(1500),
    }).catch(() => {});
    fetch(`${BASE}/omega/search?q=a&cat=all`, {
      headers: headers(),
      signal: AbortSignal.timeout(2000),
    }).catch(() => {});
  } catch {
    /* ignore background warming errors */
  }
}

export async function routeQuery(text: string, signal?: AbortSignal): Promise<string> {
  const r = await fetch(`${BASE}/omega/router`, {
    method: "POST",
    headers: headers(),
    body: JSON.stringify({ text }),
    signal: signal ?? AbortSignal.timeout(3000),
  });
  const data = await handle<{ mode: string }>(r);
  return data.mode;
}

export async function search(q: string, cat = "all", signal?: AbortSignal): Promise<SearchItem[]> {
  const r = await fetch(
    `${BASE}/omega/search?q=${encodeURIComponent(q)}&cat=${encodeURIComponent(cat)}`,
    { headers: headers(), signal: signal ?? AbortSignal.timeout(5000) },
  );
  const data = await handle<{ results: SearchItem[] }>(r);
  return data.results;
}

export async function fetchSuggestions(q: string, limit = 6, signal?: AbortSignal): Promise<WebSuggestion[]> {
  try {
    const r = await fetch(
      `${BASE}/omega/suggestions?q=${encodeURIComponent(q)}&limit=${limit}`,
      { headers: headers(), signal: signal ?? AbortSignal.timeout(3000) },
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
      };
    });
  } catch {
    return [];
  }
}

export async function launchItem(item: SearchItem): Promise<LaunchResult> {
  const r = await fetch(`${BASE}/omega/launch`, {
    method: "POST",
    headers: headers(),
    body: JSON.stringify(item),
    signal: AbortSignal.timeout(10000),
  });
  return handle<LaunchResult>(r);
}

export async function planAction(text: string): Promise<PlanResponse> {
  const r = await fetch(`${BASE}/omega/plan`, {
    method: "POST",
    headers: headers(),
    body: JSON.stringify({ text }),
    signal: AbortSignal.timeout(20000),
  });
  return handle<PlanResponse>(r);
}

export async function executeAction(text: string, confirmed: boolean): Promise<ExecuteResponse> {
  const r = await fetch(`${BASE}/omega/execute`, {
    method: "POST",
    headers: headers(),
    body: JSON.stringify({ text, confirmed }),
    signal: AbortSignal.timeout(60000),
  });
  return handle<ExecuteResponse>(r);
}

export async function fetchContext(): Promise<string> {
  try {
    const r = await fetch(`${BASE}/context`, {
      headers: headers(),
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
    headers: headers(),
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
