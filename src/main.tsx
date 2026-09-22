import { useEffect, useRef, useState, useCallback } from "react";
import { invoke } from "@tauri-apps/api/core";
import {
  setApiKey, health, routeQuery, search, launchItem, planAction,
  executeAction, streamChat, fetchContext,
} from "./api";
import type { SearchItem, Plan, PlanOutcome } from "./types";

type View = "capsule" | "results" | "ai" | "plan";

interface OutcomeState {
  plan: Plan | null;
  running: boolean;
  results: PlanOutcome[];
  allOk: boolean;
}

export default function App() {
  const [view, setView] = useState<View>("capsule");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchItem[]>([]);
  const [selected, setSelected] = useState(0);
  const [mode, setMode] = useState("search");
  const [backendUp, setBackendUp] = useState(true);
  const [aiText, setAiText] = useState("");
  const [aiBusy, setAiBusy] = useState(false);
  const [aiQuery, setAiQuery] = useState("");
  const [aiContext, setAiContext] = useState("");
  const [planState, setPlanState] = useState<OutcomeState>({
    plan: null, running: false, results: [], allOk: false,
  });
  const [toast, setToast] = useState("");

  const inputRef = useRef<HTMLInputElement>(null);
  const debounceRef = useRef<number>();
  const routeDebounceRef = useRef<number>();
  const resultsCache = useRef<Map<string, SearchItem[]>>(new Map());

  // ── boot ────────────────────────────────────────────────────────
  useEffect(() => {
    (async () => {
      try { setApiKey(await invoke("get_api_key")); } catch { /* dev in browser */ }
      setBackendUp(await health());
    })();
    inputRef.current?.focus();
    const t = setInterval(async () => setBackendUp(await health()), 15000);
    return () => clearInterval(t);
  }, []);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(""), 2600);
  }, []);

  // ── live routing + search (deterministic backend, debounced) ────
  const onQueryChange = (text: string) => {
    setQuery(text);
    clearTimeout(debounceRef.current);
    clearTimeout(routeDebounceRef.current);

    if (!text.trim()) {
      setView("capsule");
      setMode("search");
      return;
    }
    setView("results");

    routeDebounceRef.current = window.setTimeout(async () => {
      try { setMode(await routeQuery(text)); } catch { /* backend down */ }
    }, 60);

    debounceRef.current = window.setTimeout(async () => {
      const cached = resultsCache.current.get(text);
      if (cached) { setResults(cached); return; }
      try {
        const r = await search(text);
        resultsCache.current.set(text, r);
        setResults(r);
      } catch { setResults([]); }
      setSelected(0);
    }, 120);
  };

  // ── execution paths ─────────────────────────────────────────────
  const runAi = useCallback(async (q: string) => {
    setAiQuery(q);
    setAiText("");
    setAiBusy(true);
    setView("ai");
    resize(560, 420);
    try { setAiContext(await fetchContext()); } catch { /* optional */ }
    try {
      await streamChat(q, (tok) => setAiText((prev) => prev + tok));
    } catch (e) {
      setAiText((prev) => prev + `\n\n⚠ ${e instanceof Error ? e.message : e}`);
    } finally {
      setAiBusy(false);
    }
  }, []);

  const runPlan = useCallback(async (q: string, confirmed = false) => {
    setPlanState({ plan: null, running: true, results: [], allOk: false });
    setView("plan");
    resize(560, 420);
    try {
      if (!confirmed) {
        const p = await planAction(q);
        setPlanState({ plan: p.plan, running: false, results: [], allOk: false });
      } else {
        const res = await executeAction(q, true);
        setPlanState({
          plan: res.plan ?? null,
          running: false,
          results: res.outcomes ?? [],
          allOk: res.success ?? false,
        });
      }
    } catch (e) {
      setPlanState({
        plan: null, running: false, results: [], allOk: false,
      });
      showToast(e instanceof Error ? e.message : "Planning failed");
    }
  }, [showToast]);

  const runConfirmed = useCallback(async (q: string) => {
    setPlanState((s) => ({ ...s, running: true }));
    try {
      const res = await executeAction(q, true);
      setPlanState({
        plan: res.plan ?? planState.plan,
        running: false,
        results: res.outcomes ?? [],
        allOk: res.success ?? false,
      });
    } catch (e) {
      setPlanState((s) => ({ ...s, running: false }));
      showToast(e instanceof Error ? e.message : "Execution failed");
    }
  }, [planState.plan, showToast]);

  const activateItem = useCallback(async (item: SearchItem) => {
    try {
      const res = await launchItem(item);
      if (res.kind === "ai") {
        await runAi(res.query ?? item.title);
        return;
      }
      showToast(res.message ?? (res.success ? "Done" : "Failed"));
      if (res.kind === "done") hide();
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Launch failed");
    }
  }, [runAi, showToast]);

  const handleEnter = useCallback(async () => {
    const q = query.trim();
    if (!q) return;
    if (mode === "action") {
      await runPlan(q);
    } else if (selected >= 0 && results[selected]) {
      await activateItem(results[selected]);
    } else {
      await runAi(q);
    }
  }, [query, mode, results, selected, runPlan, runAi, activateItem]);

  // ── keyboard ────────────────────────────────────────────────────
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      if (view === "ai" || view === "plan") {
        setView(query.trim() ? "results" : "capsule");
        resize(680, query.trim() ? 380 : 64);
      } else if (query.trim()) {
        setQuery("");
        setView("capsule");
        resize(680, 64);
      } else {
        hide();
      }
    } else if (e.key === "Tab") {
      e.preventDefault();
      const q = query.trim();
      if (q) { runAi(q); } else { runAi("Summarize my work today"); }
    } else if (view === "results" && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      e.preventDefault();
      const d = e.key === "ArrowDown" ? 1 : -1;
      const n = Math.max(0, Math.min(results.length - 1, selected + d));
      setSelected(n);
      document.querySelector(".result-item--selected")?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      e.preventDefault();
      handleEnter();
    }
  };

  // ── helpers ─────────────────────────────────────────────────────
  function resize(w: number, h: number) {
    try { invoke("set_overlay_size", { width: w, height: h }); } catch { /* browser dev */ }
  }

  function hide() {
    try { invoke("hide_overlay"); } catch { /* browser dev */ }
  }

  const expanded = view !== "capsule";

  return (
    <div className="stage" onClick={(e) => e.stopPropagation()}>
      <div className={`palette ${expanded ? "" : "palette--capsule"}`}>
        <div className={`glass ${expanded ? "" : "glass--capsule"}`} style={{ display: "flex", flexDirection: "column" }}>
          {/* Search row */}
          <div className={`search-row ${expanded ? "search-row--panel" : ""}`}>
            <div className="omega-mark">Ω</div>
            <input
              ref={inputRef}
              className="search-input"
              value={query}
              placeholder="Search, ask, or command…"
              onChange={(e) => onQueryChange(e.target.value)}
              onKeyDown={onKey}
              spellCheck={false}
            />
            {aiBusy && <div className="spinner" />}
            {mode !== "search" && view === "results" && (
              <div className={`mode-chip mode-chip--${mode}`}>{mode}</div>
            )}
          </div>

          {/* Results */}
          {view === "results" && (
            <div className="results">
              {results.length === 0 ? (
                <div className="empty">
                  Press <span className="kbd">Tab</span> to ask Omega AI,
                  or <span className="kbd">Enter</span> to run as a command
                </div>
              ) : (
                results.map((item, i) => (
                  <div
                    key={item.id + i}
                    className={`result-item ${i === selected ? "result-item--selected" : ""}`}
                    onClick={() => activateItem(item)}
                    onMouseEnter={() => setSelected(i)}
                  >
                    <div className="result-icon">{iconFor(item)}</div>
                    <div className="result-text">
                      <div className="result-title">{item.title}</div>
                      <div className="result-sub">{item.sub}</div>
                    </div>
                    <div className="result-kind">{item.type}</div>
                    <div className="enter-hint">↵</div>
                  </div>
                ))
              )}
            </div>
          )}

          {/* AI view */}
          {view === "ai" && (
            <div className="ai-view">
              <div className="ai-query">✦ {aiQuery}</div>
              {aiContext && <div className="ai-context">{aiContext}</div>}
              <div className="ai-answer">
                {aiText}
                {aiBusy && <span className="caret" />}
              </div>
            </div>
          )}

          {/* Plan view */}
          {view === "plan" && (
            <div className="ai-view">
              {planState.running && (
                <div className="empty">
                  <div className="spinner" style={{ margin: "0 auto 10px" }} />
                  {planState.results.length === 0 ? "Planning…" : "Running…"}
                </div>
              )}
              {!planState.running && planState.plan && (
                <div className="plan-card">
                  <div className="plan-title">
                    {planState.plan.intent.replace(/_/g, " ")}
                    <span className={`risk-chip risk-chip--confirm`}
                      style={planState.plan ? {} : {}}>
                      {planState.results.length > 0
                        ? (planState.allOk ? "executed" : "with errors")
                        : "needs your OK"}
                    </span>
                  </div>
                  {planState.plan.steps.map((s, i) => {
                    const o = planState.results[i];
                    return (
                      <div className="plan-step" key={i}>
                        <div className="plan-step-num">{i + 1}</div>
                        <div>
                          <div>{s.describe || s.tool}</div>
                          {o?.message && (
                            <div className="result-sub">{o.message}</div>
                          )}
                        </div>
                        <div className={`plan-step-status ${
                          !o ? "plan-step-status--pending"
                            : o.status === "executed" ? "plan-step-status--ok"
                            : "plan-step-status--fail"}`}>
                          {!o ? "…" : o.status === "executed" ? "✓" : "✗"}
                        </div>
                      </div>
                    );
                  })}
                  <div className="plan-actions">
                    <button className="btn" onClick={() => { setView("capsule"); setQuery(""); resize(680, 64); }}>
                      Cancel
                    </button>
                    {planState.results.length === 0 ? (
                      <button className="btn btn--primary"
                        onClick={() => runConfirmed(query.trim())}>
                        Run plan
                      </button>
                    ) : (
                      <button className="btn" onClick={() => hide()}>Done</button>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Footer */}
          {view !== "capsule" && (
            <div className="footer">
              <span>
                <span className={`dot ${backendUp ? "dot--ok" : "dot--down"}`} />
                {backendUp ? "Omega local" : "backend offline"}
              </span>
              <span className="spacer" />
              <span><span className="kbd">↑↓</span>navigate</span>
              <span><span className="kbd">↵</span>run</span>
              <span><span className="kbd">Tab</span>ask AI</span>
              <span><span className="kbd">Esc</span>back</span>
            </div>
          )}
        </div>
      </div>
      {toast && (
        <div className="toast">{toast}</div>
      )}
    </div>
  );
}

function iconFor(item: SearchItem): string {
  switch (item.type) {
    case "app": return "⬡";
    case "file": return "≡";
    case "folder": return "▦";
    case "workspace": return "◈";
    case "settings": return "⚙";
    case "action": return "⚡";
    case "ai": return "✦";
    default: return "•";
  }
}

// Window resize helper defined after component to keep hoisting simple
function resizeWindow(w: number, h: number) {
  // delegated to inline resize(); kept for future external use
}
