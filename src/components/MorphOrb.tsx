import React, { useState, useRef, useEffect, useCallback, useMemo } from "react";
import {
  IconFileText,
  IconX,
  IconArrowUp,
  IconCopy,
  IconPlus,
} from "@tabler/icons-react";
import {
  streamChat,
  planAction,
  executeAction,
  fetchContext,
  streamDocumentAnalysis,
  pickNativeFile,
  fetchRecentDocuments,
  search,
  fetchOllamaStatus,
  type OllamaStatus,
} from "../api";
import type { Plan, PlanOutcome, ActiveFileContext, SearchItem } from "../types";
import { HandoffBeam } from "./handoff-beam";

export interface MorphOrbProps {
  onClose: () => void;
  onSwitchToLauncher: () => void;
  initialQuery?: string;
  initialFile?: ActiveFileContext | null;
  initialAction?: "analyze" | "summarize" | "explain" | null;
  onSelectFile?: (file: ActiveFileContext) => void;
  onClearFile?: () => void;
  backendUp: boolean;
  showToast: (msg: string) => void;
}

type OrbState = "idle" | "morphing-to-orb" | "thinking" | "morphing-to-card" | "card" | "file-picker";

const STATUS_LABELS = [
  "Thinking",
  "Searching",
  "Analyzing",
  "Composing",
];

const AI_SUGGESTIONS = [
  "Summarize what I worked on today",
  "Activate Study Mode",
  "Activate Gaming Mode",
  "Restore coding workspace",
  "Open Task Manager",
  "Take a screenshot",
];

const DOCUMENT_FOLLOWUP_CHIPS = [
  "Make this simpler",
  "Explain in more detail",
  "Give practical examples",
  "What are the main conclusions?",
];

export function MorphOrb({
  onClose,
  onSwitchToLauncher,
  initialQuery = "",
  initialFile = null,
  initialAction = null,
  onSelectFile,
  onClearFile,
  backendUp,
  showToast,
}: MorphOrbProps) {
  const [state, setState] = useState<OrbState>("idle");
  const [inputVal, setInputVal] = useState(initialQuery);
  const [activeQuery, setActiveQuery] = useState("");
  const [statusIndex, setStatusIndex] = useState(0);
  const [progressLabel, setProgressLabel] = useState<string>("");
  const [answerText, setAnswerText] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [ollamaStatus, setOllamaStatus] = useState<OllamaStatus | null>(null);

  // Active document context
  const [activeFile, setActiveFile] = useState<ActiveFileContext | null>(initialFile);
  const [currentAction, setCurrentAction] = useState<"analyze" | "summarize" | "explain">(initialAction || "analyze");
  const [conversationHistory, setConversationHistory] = useState<Array<{ role: string; content: string }>>([]);

  // File Picker modal / state
  const [pickerSearchQuery, setPickerSearchQuery] = useState("");
  const [pickerResults, setPickerResults] = useState<SearchItem[]>([]);
  const [recentDocs, setRecentDocs] = useState<Array<{ path: string; name: string; ext: string; size_bytes: number }>>([]);
  const [isSearchingPicker, setIsSearchingPicker] = useState(false);

  // Follow-up input in card view
  const [followUpVal, setFollowUpVal] = useState("");

  // Plan state if query triggered a deterministic computer action
  const [plan, setPlan] = useState<Plan | null>(null);
  const [planOutcomes, setPlanOutcomes] = useState<PlanOutcome[]>([]);
  const [planRunning, setPlanRunning] = useState(false);
  const [planAllOk, setPlanAllOk] = useState(false);
  const [planTitle, setPlanTitle] = useState("");

  const inputRef = useRef<HTMLInputElement>(null);
  const followUpInputRef = useRef<HTMLInputElement>(null);
  const pickerInputRef = useRef<HTMLInputElement>(null);
  const statusTimerRef = useRef<number>();
  const isExecutingRef = useRef(false);
  const lastInitialFileRef = useRef<string | null>(initialFile?.path ?? null);

  // Sync initialFile or initialAction when passed from parent
  useEffect(() => {
    if (initialFile) {
      if (lastInitialFileRef.current !== initialFile.path) {
        lastInitialFileRef.current = initialFile.path;
        setConversationHistory([]);
        setAnswerText("");
        setErrorMsg(null);
      }
      setActiveFile(initialFile);
    }
    if (initialAction) {
      setCurrentAction(initialAction);
    }
  }, [initialFile, initialAction]);

  // Focus input on mount or when returning to idle
  useEffect(() => {
    if (state === "idle") {
      setTimeout(() => inputRef.current?.focus(), 40);
    } else if (state === "card") {
      setTimeout(() => followUpInputRef.current?.focus(), 80);
    } else if (state === "file-picker") {
      setTimeout(() => pickerInputRef.current?.focus(), 50);
      loadRecentDocuments();
    }
  }, [state]);

  // Load recent documents when entering file picker
  const loadRecentDocuments = useCallback(async () => {
    try {
      const docs = await fetchRecentDocuments();
      setRecentDocs(docs);
    } catch {
      setRecentDocs([]);
    }
  }, []);

  // Search files inside picker
  useEffect(() => {
    if (state !== "file-picker") return;
    const q = pickerSearchQuery.trim();
    if (!q) {
      setPickerResults([]);
      return;
    }
    const timer = setTimeout(async () => {
      setIsSearchingPicker(true);
      try {
        const res = await search(q, "file");
        setPickerResults(res.slice(0, 8));
      } catch {
        setPickerResults([]);
      } finally {
        setIsSearchingPicker(false);
      }
    }, 180);
    return () => clearTimeout(timer);
  }, [pickerSearchQuery, state]);

  // Cycle thinking status messages smoothly when not using a custom progress label
  useEffect(() => {
    if (state === "thinking") {
      setStatusIndex(0);
      statusTimerRef.current = window.setInterval(() => {
        setStatusIndex((prev) => (prev + 1) % STATUS_LABELS.length);
      }, 1200);
    } else {
      clearInterval(statusTimerRef.current);
    }
    return () => clearInterval(statusTimerRef.current);
  }, [state]);

  // Document analysis execution
  const runDocumentAnalysis = useCallback(async (
    targetFile: ActiveFileContext,
    action: "analyze" | "summarize" | "explain" = "analyze",
    query: string = ""
  ) => {
    if (isExecutingRef.current) return;
    isExecutingRef.current = true;

    setActiveFile(targetFile);
    setCurrentAction(action);
    const titleText = query ? `${query}` : `Analysis of ${targetFile.name}`;
    setActiveQuery(titleText);
    setErrorMsg(null);
    setAnswerText("");
    setPlan(null);
    setPlanOutcomes([]);
    setPlanRunning(false);
    setPlanAllOk(false);
    setCopied(false);
    setProgressLabel(`Reading '${targetFile.name}'...`);

    // 1. Transition to orb
    setState("morphing-to-orb");
    await new Promise((r) => setTimeout(r, 260));
    setState("thinking");

    let streamedText = "";
    try {
      setIsStreaming(true);
      const fullRes = await streamDocumentAnalysis(
        targetFile.path,
        query ? "ask" : action,
        query,
        (stage, label) => {
          setProgressLabel(label);
        },
        (tok) => {
          streamedText += tok;
          setAnswerText(streamedText);
        },
        conversationHistory
      );

      const finalOutput = (fullRes || streamedText).trim();
      if (!finalOutput) {
        setAnswerText("");
        setErrorMsg("No analysis output was generated. Please check that Ollama is running and retry.");
        setIsStreaming(false);
        isExecutingRef.current = false;
        setState("morphing-to-card");
        await new Promise((r) => setTimeout(r, 260));
        setState("card");
        return;
      }
      setAnswerText(fullRes || streamedText);

      // Record in conversation history for multi-turn Q&A
      setConversationHistory((prev) => [
        ...prev,
        { role: "user", content: query || "Analyze this file" },
        { role: "assistant", content: fullRes || streamedText },
      ]);

      setIsStreaming(false);
      isExecutingRef.current = false;
      setProgressLabel("");
      setState("morphing-to-card");
      await new Promise((r) => setTimeout(r, 260));
      setState("card");
    } catch (err: unknown) {
      console.error("Document analysis error:", err);
      const msg = err instanceof Error ? err.message : String(err);
      setErrorMsg(msg);
      setState("morphing-to-card");
      await new Promise((r) => setTimeout(r, 260));
      setState("card");
    } finally {
      setIsStreaming(false);
      isExecutingRef.current = false;
      setProgressLabel("");
    }
  }, [conversationHistory]);

  // Standard submit handler
  const handleSubmit = useCallback(async (queryToRun?: string) => {
    const q = (queryToRun ?? inputVal).trim();
    if (!q || isExecutingRef.current) return;

    // Check if query is asking to analyze without an active file
    const lowerQ = q.toLowerCase();
    const isDocCommand = lowerQ.includes("analyze this file") ||
      lowerQ.includes("analyze this doc") ||
      lowerQ.includes("summarize this file") ||
      lowerQ.includes("explain this file") ||
      lowerQ === "analyze" ||
      lowerQ === "summarize" ||
      lowerQ === "explain";

    if (!activeFile && isDocCommand) {
      setCurrentAction("analyze");
      setState("file-picker");
      return;
    }

    // If an active file is selected, route prompt to document Q&A
    if (activeFile) {
      if (lowerQ === "analyze" || lowerQ === "analyze this file" || lowerQ === "analyze this" ||
        lowerQ === "summarize" || lowerQ === "summarize this file" ||
        lowerQ === "explain" || lowerQ === "explain this file") {
        await runDocumentAnalysis(activeFile, "analyze", "");
        return;
      }
      await runDocumentAnalysis(activeFile, currentAction, q);
      return;
    }

    // Standard general AI / Plan execution
    isExecutingRef.current = true;
    setActiveQuery(q);
    setErrorMsg(null);
    setAnswerText("");
    setPlan(null);
    setPlanOutcomes([]);
    setPlanRunning(false);
    setPlanAllOk(false);
    setCopied(false);
    setProgressLabel("");

    // 1. Transition from pill to orb
    setState("morphing-to-orb");
    await new Promise((r) => setTimeout(r, 280));
    setState("thinking");

    let streamedSoFar = "";
    try {
      fetchContext().catch(() => { });

      let planHandled = false;
      try {
        const planRes = await planAction(q);
        if (planRes && planRes.plan && planRes.plan.steps.length > 0) {
          planHandled = true;
          if (planRes.needs_confirmation) {
            setPlan(planRes.plan);
            setPlanTitle(planRes.plan.intent.replace(/_/g, " "));
            setState("morphing-to-card");
            await new Promise((r) => setTimeout(r, 260));
            setState("card");
            isExecutingRef.current = false;
            return;
          }

          const execRes = await executeAction(q, true);
          setPlan(execRes.plan ?? planRes.plan);
          setPlanOutcomes(execRes.outcomes ?? []);
          setPlanAllOk(execRes.success ?? false);
          setPlanTitle((execRes.plan ?? planRes.plan).intent.replace(/_/g, " "));

          setState("morphing-to-card");
          await new Promise((r) => setTimeout(r, 260));
          setState("card");
          isExecutingRef.current = false;
          return;
        }
      } catch (err) {
        console.warn("Action planner check skipped, streaming chat:", err);
      }

      if (!planHandled) {
        setIsStreaming(true);
        const fullResponse = await streamChat(q, (tok) => {
          streamedSoFar += tok;
          setAnswerText(streamedSoFar);
        });

        setAnswerText(fullResponse || streamedSoFar || "Done.");
        setIsStreaming(false);
        isExecutingRef.current = false;

        setState("morphing-to-card");
        await new Promise((r) => setTimeout(r, 260));
        setState("card");
      }
    } catch (err: unknown) {
      console.error("AI prompt execution error:", err);
      const msg = err instanceof Error ? err.message : String(err);
      setErrorMsg(msg);
      setState("morphing-to-card");
      await new Promise((r) => setTimeout(r, 260));
      setState("card");
    } finally {
      setIsStreaming(false);
      isExecutingRef.current = false;
    }
  }, [inputVal, activeFile, currentAction, runDocumentAnalysis]);

  // Trigger analysis automatically on mount if file and action were provided
  useEffect(() => {
    fetchOllamaStatus().then((st) => {
      if (st) setOllamaStatus(st);
    });
    if (initialFile && initialAction && state === "idle") {
      runDocumentAnalysis(initialFile, initialAction, "");
    } else if (initialQuery && initialQuery.trim() && state === "idle") {
      handleSubmit(initialQuery);
    }
  }, []);

  // Handle native file picker button
  const handleBrowseNative = useCallback(async () => {
    try {
      const res = await pickNativeFile();
      if (!res.cancelled && res.path) {
        const fileObj: ActiveFileContext = {
          path: res.path,
          name: res.name || res.path.split(/[/\\]/).pop() || "Document",
          ext: res.ext,
          size_bytes: res.size_bytes,
        };
        setActiveFile(fileObj);
        onSelectFile?.(fileObj);
        await runDocumentAnalysis(fileObj, currentAction, "");
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to open file picker");
    }
  }, [currentAction, onSelectFile, runDocumentAnalysis, showToast]);

  const handleSelectFileItem = useCallback(async (path: string, name: string) => {
    const fileObj: ActiveFileContext = { path, name };
    setActiveFile(fileObj);
    setConversationHistory([]);
    onSelectFile?.(fileObj);
    await runDocumentAnalysis(fileObj, currentAction, "");
  }, [currentAction, onSelectFile, runDocumentAnalysis]);

  const handleClearActiveFile = useCallback(() => {
    setActiveFile(null);
    onClearFile?.();
    setConversationHistory([]);
    handleNewQuestion();
    showToast("Cleared active document");
  }, [onClearFile, showToast]);

  const handleRunConfirmedPlan = useCallback(async () => {
    if (!activeQuery || !plan) return;
    setPlanRunning(true);
    try {
      const res = await executeAction(activeQuery, true);
      setPlan(res.plan ?? plan);
      setPlanOutcomes(res.outcomes ?? []);
      setPlanAllOk(res.success ?? false);
      setPlanTitle((res.plan ?? plan)?.intent.replace(/_/g, " ") || "");
      showToast("Plan executed successfully");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Plan execution failed");
    } finally {
      setPlanRunning(false);
    }
  }, [activeQuery, plan, showToast]);

  const handleNewQuestion = useCallback(() => {
    setState("idle");
    setInputVal("");
    setFollowUpVal("");
    setActiveQuery("");
    setAnswerText("");
    setErrorMsg(null);
    setPlan(null);
    setPlanOutcomes([]);
    setPlanRunning(false);
    setPlanAllOk(false);
    setCopied(false);
    setTimeout(() => inputRef.current?.focus(), 50);
  }, []);

  const handleCopy = useCallback(() => {
    if (!answerText) return;
    navigator.clipboard.writeText(answerText).then(() => {
      setCopied(true);
      showToast("Copied to clipboard");
      setTimeout(() => setCopied(false), 2000);
    });
  }, [answerText, showToast]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.preventDefault();
      handleSubmit();
    } else if (e.key === "Escape") {
      e.preventDefault();
      if (inputVal.trim()) {
        setInputVal("");
      } else {
        onSwitchToLauncher();
      }
    } else if (e.key === "Backspace" && inputVal === "") {
      e.preventDefault();
      onSwitchToLauncher();
    }
  };

  const handleFollowUpKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && followUpVal.trim()) {
      e.preventDefault();
      const q = followUpVal.trim();
      setFollowUpVal("");
      if (activeFile) {
        runDocumentAnalysis(activeFile, currentAction, q);
      } else {
        handleSubmit(q);
      }
    }
  };

  return (
    <div className={`mo-wrapper ${state !== "idle" ? "mo-wrapper--active" : ""}`}>
      {/* ── Simplified Clean Top Header ── */}
      <div className="mo-top-bar">
        {activeFile ? (
          <div className="mo-header-doc" title={activeFile.path}>
            <IconFileText size={15} stroke={1.8} className="mo-header-doc-icon" />
            <span className="mo-header-doc-name">{activeFile.name}</span>
          </div>
        ) : (
          <div className="mo-header-doc">
            <IconFileText size={15} stroke={1.8} className="mo-header-doc-icon" />
            <span className="mo-header-doc-name">Document Analysis</span>
          </div>
        )}

        <div className="mo-header-spacer" />

        <button
          type="button"
          className="mo-header-close-btn"
          onClick={onClose}
          title="Close (Esc)"
        >
          <IconX size={15} stroke={2} />
        </button>
      </div>

      {/* ── 0. FILE PICKER VIEW: When user triggers analyze without file ── */}
      {state === "file-picker" && (
        <div className="mo-picker-stage">
          <div className="mo-picker-card">
            <div className="mo-picker-header">
              <div className="mo-picker-title">
                <IconFileText size={16} stroke={1.8} className="mo-picker-title-icon" />
                <span>Select a Document to Analyze</span>
              </div>
              <button
                type="button"
                className="mo-picker-close-btn"
                onClick={() => setState("idle")}
                title="Close"
              >
                <IconX size={15} stroke={2} />
              </button>
            </div>

            {/* Native Browse Action */}
            <div className="mo-picker-browse-row">
              <button
                type="button"
                className="mo-browse-btn"
                onClick={handleBrowseNative}
              >
                <span className="mo-browse-icon">📂</span>
                <span>Browse with Windows File Picker...</span>
              </button>
              <div className="mo-picker-hint">Supports PDF, DOCX, PPTX, TXT, Markdown, and code</div>
            </div>

            {/* Quick Search Input */}
            <div className="mo-picker-search-wrap">
              <input
                ref={pickerInputRef}
                className="mo-picker-search-input"
                placeholder="Search local documents..."
                value={pickerSearchQuery}
                onChange={(e) => setPickerSearchQuery(e.target.value)}
              />
              {isSearchingPicker && <div className="omega-btn-spinner" />}
            </div>

            {/* Search Results if user searched */}
            {pickerResults.length > 0 && (
              <div className="mo-picker-results-section">
                <div className="mo-picker-section-title">Matching Documents</div>
                <div className="mo-picker-list">
                  {pickerResults.map((item) => (
                    <div
                      key={item.id}
                      className="mo-picker-item"
                      onClick={() => handleSelectFileItem(item.path || item.target || "", item.title)}
                    >
                      <span className="mo-picker-item-icon">📄</span>
                      <div className="mo-picker-item-info">
                        <div className="mo-picker-item-name">{item.title}</div>
                        <div className="mo-picker-item-sub">{item.path || item.sub}</div>
                      </div>
                      <span className="mo-picker-item-action">Select →</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Recent Documents Section */}
            {pickerResults.length === 0 && recentDocs.length > 0 && (
              <div className="mo-picker-results-section">
                <div className="mo-picker-section-title">Recent Documents</div>
                <div className="mo-picker-list">
                  {recentDocs.map((doc, idx) => (
                    <div
                      key={doc.path + idx}
                      className="mo-picker-item"
                      onClick={() => handleSelectFileItem(doc.path, doc.name)}
                    >
                      <span className="mo-picker-item-icon">📄</span>
                      <div className="mo-picker-item-info">
                        <div className="mo-picker-item-name">{doc.name}</div>
                        <div className="mo-picker-item-sub">{doc.path}</div>
                      </div>
                      <span className="mo-picker-item-size">
                        {(doc.size_bytes / 1024).toFixed(0)} KB
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ── 1. IDLE STATE: Unified Sleek Command Pill ── */}
      {state === "idle" && (
        <div className="mo-idle-stage">
          <HandoffBeam
            phase="idle"
            radius={40}
            reach={13}
            intensity={0.76}
            palette="ember"
            className="omega-search-pill"
          >
            <div className="omega-search-row">
              <div className="omega-input-wrap">
                <input
                  ref={inputRef}
                  className="omega-search-input"
                  value={inputVal}
                  onChange={(e) => setInputVal(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder={
                    activeFile
                      ? `Ask a question about ${activeFile.name}...`
                      : "Ask anything, or 'summarize this file'"
                  }
                  spellCheck={false}
                  autoFocus
                />
              </div>

              {inputVal.trim() !== "" && (
                <button
                  type="button"
                  className="omega-clear-btn"
                  onClick={() => {
                    setInputVal("");
                    inputRef.current?.focus();
                  }}
                  title="Clear prompt"
                >
                  ✕
                </button>
              )}

              <button
                type="button"
                className={`omega-circle-btn omega-circle-btn--send ${inputVal.trim() ? "omega-circle-btn--send-active" : ""}`}
                onClick={() => handleSubmit()}
                disabled={!inputVal.trim()}
                title="Send to Omega AI (Enter)"
              >
                <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="12" y1="19" x2="12" y2="5" />
                  <polyline points="5 12 12 5 19 12" />
                </svg>
              </button>
            </div>
          </HandoffBeam>

          {ollamaStatus && ollamaStatus.status !== "ready" && (
            <div
              style={{
                marginTop: 4,
                padding: "10px 14px",
                borderRadius: 12,
                background: "rgba(236, 92, 19, 0.1)",
                border: "1px solid rgba(236, 92, 19, 0.35)",
                color: "#f5f6f8",
                fontSize: 12,
                lineHeight: 1.45,
                whiteSpace: "pre-line",
              }}
            >
              <strong style={{ color: "#ff9d5c", display: "block", marginBottom: 4 }}>
                {ollamaStatus.message}
              </strong>
              <span style={{ color: "rgba(245, 246, 248, 0.8)" }}>
                {ollamaStatus.instructions}
              </span>
            </div>
          )}

          {/* Quick operations prompt pills */}
          <div className="mo-suggestions-wrap">
            <div className="mo-suggestions-label">
              {activeFile ? `Document Actions: ${activeFile.name}` : "Quick Operations"}
            </div>
            <div className="mo-suggestion-pills">
              {activeFile ? (
                <>
                  <button
                    className="mo-sug-pill"
                    onClick={() => runDocumentAnalysis(activeFile, "analyze", "")}
                  >
                    <IconFileText size={13} stroke={1.8} />
                    <span>Analyze {activeFile.name}</span>
                  </button>
                  <button
                    className="mo-sug-pill"
                    onClick={() => runDocumentAnalysis(activeFile, "analyze", "Explain technical terminology")}
                  >
                    <IconFileText size={13} stroke={1.8} />
                    <span>Explain Technical Terms</span>
                  </button>
                </>
              ) : (
                <>
                  <button
                    className="mo-sug-pill"
                    onClick={() => {
                      setCurrentAction("analyze");
                      setState("file-picker");
                    }}
                  >
                    <IconFileText size={13} stroke={1.8} />
                    <span>Analyze a document...</span>
                  </button>
                  {AI_SUGGESTIONS.slice(0, 4).map((sug) => (
                    <button
                      key={sug}
                      className="mo-sug-pill"
                      onClick={() => {
                        setInputVal(sug);
                        handleSubmit(sug);
                      }}
                    >
                      <span>{sug}</span>
                    </button>
                  ))}
                </>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ── 2. MORPHING & THINKING STATE: Animated 3D Dotted Sphere with Real Stage Feedback ── */}
      {(state === "morphing-to-orb" || state === "thinking") && (
        <div className="mo-thinking-stage">
          <div className="mo-query-banner">
            <IconFileText size={15} stroke={1.8} className="mo-query-doc-icon" />
            <span className="mo-query-text">{activeQuery}</span>
          </div>

          <div className="mo-orb-container">
            <div className="mo-orb-halo" />
            <DottedOrbCanvas isThinking={state === "thinking"} />
          </div>

          <div className="mo-status-indicator">
            <span className="mo-status-dot" />
            <span className="mo-status-label">
              {progressLabel || `${STATUS_LABELS[statusIndex]}...`}
            </span>
          </div>
        </div>
      )}

      {/* ── 3. ANSWER CARD STATE: Clean Desktop Analysis Card ── */}
      {(state === "morphing-to-card" || state === "card") && (
        <div className="mo-card-stage">
          <div className="mo-answer-card">
            {/* Header: Document Query & Title with Minimal Close */}
            <div className="mo-card-header">
              <div className="mo-card-query">
                <IconFileText size={15} stroke={1.8} className="mo-card-doc-icon" />
                <span className="mo-card-query-text">{activeQuery}</span>
              </div>
              <button
                type="button"
                className="mo-card-close-btn"
                onClick={onClose}
                title="Close analysis (Esc)"
              >
                <IconX size={14} stroke={2} />
              </button>
            </div>

            {/* Body: Formatted Text or Plan Steps */}
            <div className="mo-card-body">
              {errorMsg ? (
                <div className="mo-error-box">
                  <div className="mo-error-title">⚠ Analysis Failed</div>
                  <div className="mo-error-msg" style={{ whiteSpace: "pre-line" }}>{errorMsg}</div>
                  {activeFile && (
                    <div style={{ marginTop: 10 }}>
                      <button
                        type="button"
                        className="mo-footer-btn"
                        onClick={() => runDocumentAnalysis(activeFile, currentAction, "")}
                      >
                        Retry Analysis
                      </button>
                    </div>
                  )}
                </div>
              ) : plan ? (
                <div className="mo-plan-view">
                  <div className="mo-plan-heading">
                    <span>{planTitle || plan.intent.replace(/_/g, " ")}</span>
                    <span className={`mo-risk-chip ${plan.steps.length === 0 ? "mo-risk-chip--safe" : "mo-risk-chip--confirm"}`}>
                      {planOutcomes.length > 0
                        ? (planAllOk ? "Completed" : "Finished with issues")
                        : "Action confirmation"}
                    </span>
                  </div>

                  <div className="mo-plan-steps">
                    {plan.steps.map((s, i) => {
                      const outcome = planOutcomes[i];
                      return (
                        <div className="mo-plan-step" key={i}>
                          <div className="mo-step-idx">{i + 1}</div>
                          <div className="mo-step-desc">
                            <div className="mo-step-title">{s.describe || s.tool}</div>
                            {outcome?.message && (
                              <div className="mo-step-sub">{outcome.message}</div>
                            )}
                          </div>
                          <div className={`mo-step-badge ${!outcome ? "mo-step-badge--pending"
                            : outcome.status === "executed" ? "mo-step-badge--ok"
                              : "mo-step-badge--fail"
                            }`}>
                            {!outcome ? "…" : outcome.status === "executed" ? "✓" : "✗"}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  <div className="mo-plan-actions">
                    <button className="mo-btn mo-btn--ghost" onClick={handleNewQuestion}>
                      Cancel
                    </button>
                    {planOutcomes.length === 0 ? (
                      <button
                        className="mo-btn mo-btn--primary"
                        onClick={handleRunConfirmedPlan}
                        disabled={planRunning}
                      >
                        {planRunning ? "Running..." : "Run Plan"}
                      </button>
                    ) : (
                      <button className="mo-btn mo-btn--primary" onClick={onClose}>
                        Done
                      </button>
                    )}
                  </div>
                </div>
              ) : (
                <MarkdownRenderer text={answerText} isStreaming={isStreaming} />
              )}
            </div>

            {/* Follow-up Question Bar for Document Context */}
            {activeFile && (
              <div className="mo-followup-section">
                <div className="mo-followup-chips">
                  {DOCUMENT_FOLLOWUP_CHIPS.map((chip) => (
                    <button
                      key={chip}
                      type="button"
                      className="mo-followup-chip"
                      onClick={() => runDocumentAnalysis(activeFile, currentAction, chip)}
                    >
                      {chip}
                    </button>
                  ))}
                </div>
                <div className="mo-followup-input-wrap">
                  <input
                    ref={followUpInputRef}
                    className="mo-followup-input"
                    placeholder={`Ask a follow-up about ${activeFile.name}...`}
                    value={followUpVal}
                    onChange={(e) => setFollowUpVal(e.target.value)}
                    onKeyDown={handleFollowUpKeyDown}
                  />
                  <button
                    type="button"
                    className="mo-followup-send"
                    onClick={() => {
                      if (followUpVal.trim()) {
                        const q = followUpVal.trim();
                        setFollowUpVal("");
                        runDocumentAnalysis(activeFile, currentAction, q);
                      }
                    }}
                    disabled={!followUpVal.trim()}
                    title="Send follow-up (Enter)"
                  >
                    <IconArrowUp size={14} stroke={2.4} />
                  </button>
                </div>
              </div>
            )}

            {/* Footer Actions: New Question, Copy, and Esc */}
            <div className="mo-card-footer">
              <button
                type="button"
                className="mo-footer-btn"
                onClick={handleNewQuestion}
                title="Start a new analysis"
              >
                <IconPlus size={13} stroke={2} />
                <span>New Question</span>
              </button>

              <div className="mo-footer-spacer" />

              {answerText && !plan && (
                <button
                  type="button"
                  className="mo-footer-btn"
                  onClick={handleCopy}
                  title="Copy analysis to clipboard"
                >
                  <IconCopy size={13} stroke={1.8} />
                  <span>{copied ? "Copied!" : "Copy"}</span>
                </button>
              )}

              <button
                type="button"
                className="mo-footer-btn mo-footer-btn--ghost"
                onClick={onClose}
                title="Close (Esc)"
              >
                <span>Esc</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ───────────────────────────────────────────────────────────────────────
// Dotted 3D Animated AI Sphere (Canvas)
// ───────────────────────────────────────────────────────────────────────
function DottedOrbCanvas({ isThinking }: { isThinking: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let animId: number;
    let t = 0;

    const numPoints = 210;
    const points: Array<{ x: number; y: number; z: number; baseR: number }> = [];
    const goldenRatio = (1 + Math.sqrt(5)) / 2;

    for (let i = 0; i < numPoints; i++) {
      const theta = (2 * Math.PI * i) / goldenRatio;
      const y = 1 - (i / (numPoints - 1)) * 2;
      const radiusAtY = Math.sqrt(Math.max(0, 1 - y * y));
      const x = Math.cos(theta) * radiusAtY;
      const z = Math.sin(theta) * radiusAtY;
      points.push({ x, y, z, baseR: 1.1 + (i % 3) * 0.4 });
    }

    const sphereRadius = 46;
    const width = canvas.width;
    const height = canvas.height;
    const cx = width / 2;
    const cy = height / 2;
    const fov = 220;

    const render = () => {
      t += 0.024;
      ctx.clearRect(0, 0, width, height);

      const pulse = 1 + Math.sin(t * 2.5) * 0.09;
      const glowGrad = ctx.createRadialGradient(cx, cy, 2, cx, cy, sphereRadius * 1.15 * pulse);
      glowGrad.addColorStop(0, "rgba(168, 85, 247, 0.45)");
      glowGrad.addColorStop(0.35, "rgba(125, 140, 255, 0.28)");
      glowGrad.addColorStop(0.75, "rgba(59, 130, 246, 0.12)");
      glowGrad.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = glowGrad;
      ctx.beginPath();
      ctx.arc(cx, cy, sphereRadius * 1.15 * pulse, 0, Math.PI * 2);
      ctx.fill();

      const rotY = t * 0.85;
      const rotX = Math.sin(t * 0.45) * 0.35 + 0.15;
      const cosY = Math.cos(rotY);
      const sinY = Math.sin(rotY);
      const cosX = Math.cos(rotX);
      const sinX = Math.sin(rotX);

      const projected: Array<{ px: number; py: number; pz: number; r: number; alpha: number }> = [];

      for (let i = 0; i < points.length; i++) {
        const pt = points[i];
        const wave = Math.sin(t * 3.2 + pt.y * 3.5) * 0.05;
        const rCurrent = sphereRadius * (1 + wave);

        const x0 = pt.x * rCurrent;
        const y0 = pt.y * rCurrent;
        const z0 = pt.z * rCurrent;

        const x1 = x0 * cosY - z0 * sinY;
        const z1 = z0 * cosY + x0 * sinY;

        const y2 = y0 * cosX - z1 * sinX;
        const z2 = z1 * cosX + y0 * sinX;

        const scale = fov / (fov + z2);
        const px = cx + x1 * scale;
        const py = cy + y2 * scale;
        const depthNorm = (z2 + sphereRadius) / (2 * sphereRadius);
        const alpha = Math.max(0.12, Math.min(0.96, depthNorm * 0.88 + 0.1));
        const r = pt.baseR * scale * (0.75 + depthNorm * 0.65);

        projected.push({ px, py, pz: z2, r, alpha });
      }

      projected.sort((a, b) => a.pz - b.pz);

      for (let i = 0; i < projected.length; i++) {
        const p1 = projected[i];
        if (p1.pz < -8) continue;
        for (let j = i + 1; j < Math.min(i + 5, projected.length); j++) {
          const p2 = projected[j];
          const dx = p1.px - p2.px;
          const dy = p1.py - p2.py;
          const distSq = dx * dx + dy * dy;
          if (distSq < 280) {
            const dist = Math.sqrt(distSq);
            const lineAlpha = (1 - dist / 16.7) * 0.14 * p1.alpha;
            ctx.strokeStyle = `rgba(236, 92, 19, ${lineAlpha})`;
            ctx.lineWidth = 0.55;
            ctx.beginPath();
            ctx.moveTo(p1.px, p1.py);
            ctx.lineTo(p2.px, p2.py);
            ctx.stroke();
          }
        }
      }

      for (const p of projected) {
        ctx.beginPath();
        ctx.arc(p.px, p.py, Math.max(0.5, p.r), 0, Math.PI * 2);
        if (p.alpha > 0.65) {
          ctx.fillStyle = `rgba(255, 235, 220, ${p.alpha})`;
        } else {
          ctx.fillStyle = `rgba(255, 122, 46, ${p.alpha})`;
        }
        ctx.fill();
      }

      animId = requestAnimationFrame(render);
    };

    render();
    return () => cancelAnimationFrame(animId);
  }, [isThinking]);

  return (
    <canvas
      ref={canvasRef}
      width={136}
      height={136}
      className="mo-canvas-orb"
    />
  );
}

// ───────────────────────────────────────────────────────────────────────
// Markdown Renderer for Structured Document Output
// ───────────────────────────────────────────────────────────────────────
function MarkdownRenderer({ text, isStreaming }: { text: string; isStreaming: boolean }) {
  const renderedElements = useMemo(() => {
    if (!text) return null;
    const lines = text.split("\n");
    const elements: React.ReactNode[] = [];
    let inList = false;
    let listItems: React.ReactNode[] = [];

    const flushList = () => {
      if (inList && listItems.length > 0) {
        elements.push(
          <ul key={`ul-${elements.length}`} className="mo-md-ul">
            {listItems}
          </ul>
        );
        listItems = [];
        inList = false;
      }
    };

    lines.forEach((line, idx) => {
      const trimmed = line.trim();
      if (!trimmed) {
        flushList();
        return;
      }

      if (trimmed.startsWith("### ")) {
        flushList();
        elements.push(
          <h3 key={`h3-${idx}`} className="mo-md-h3">
            {renderInlineMarkdown(trimmed.slice(4))}
          </h3>
        );
      } else if (trimmed.startsWith("## ")) {
        flushList();
        elements.push(
          <h2 key={`h2-${idx}`} className="mo-md-h2">
            {renderInlineMarkdown(trimmed.slice(3))}
          </h2>
        );
      } else if (trimmed.startsWith("# ")) {
        flushList();
        elements.push(
          <h1 key={`h1-${idx}`} className="mo-md-h1">
            {renderInlineMarkdown(trimmed.slice(2))}
          </h1>
        );
      } else if (trimmed.startsWith("- ") || trimmed.startsWith("* ") || /^\d+\.\s/.test(trimmed)) {
        inList = true;
        const itemContent = trimmed.replace(/^[-*]\s+|\d+\.\s+/, "");
        listItems.push(
          <li key={`li-${idx}`} className="mo-md-li">
            {renderInlineMarkdown(itemContent)}
          </li>
        );
      } else {
        flushList();
        elements.push(
          <p key={`p-${idx}`} className="mo-md-p">
            {renderInlineMarkdown(trimmed)}
          </p>
        );
      }
    });

    flushList();
    return elements;
  }, [text]);

  return (
    <div className="mo-answer-text mo-answer-markdown">
      {renderedElements}
      {isStreaming && <span className="caret" />}
    </div>
  );
}

function renderInlineMarkdown(str: string): React.ReactNode {
  // Parse bold (**text**) and code (`code`)
  const parts = str.split(/(\*\*.*?\*\*|`.*?`)/g);
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={i} className="mo-md-bold">{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code key={i} className="mo-md-code">{part.slice(1, -1)}</code>;
    }
    return part;
  });
}
