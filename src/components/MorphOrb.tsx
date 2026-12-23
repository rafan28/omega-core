import React, { useState, useRef, useEffect, useCallback, useMemo } from "react";
import {
  IconFile,
  IconFileText,
  IconFileSearch,
  IconAlignLeft,
  IconBook2,
  IconMessageCircle,
  IconX,
  IconArrowUp,
  IconCopy,
  IconPlus,
  IconSearch,
  IconFolderOpen,
  IconAlertTriangle,
  IconArrowRight,
  IconFileTypePdf,
  IconFileTypeDoc,
  IconFileTypeXls,
  IconFileTypePpt,
} from "@tabler/icons-react";
import { ThemeToggle } from "./ThemeToggle";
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

const ACTION_LABELS: Record<string, string> = {
  analyze: "Analyze",
  summarize: "Summarize",
  explain: "Explain",
  ask: "Question",
};

function formatSize(bytes: number): string {
  if (!bytes || bytes <= 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function DocTypeIcon({ name, size = 15 }: { name: string; size?: number }) {
  const lower = (name || "").toLowerCase();
  const cls = "mo-doc-type-icon";
  if (lower.endsWith(".pdf")) return <IconFileTypePdf size={size} stroke={1.7} className={`${cls} tabler-icon--pdf`} />;
  if (lower.endsWith(".doc") || lower.endsWith(".docx") || lower.endsWith(".rtf") || lower.endsWith(".odt"))
    return <IconFileTypeDoc size={size} stroke={1.7} className={`${cls} tabler-icon--doc`} />;
  if (lower.endsWith(".xls") || lower.endsWith(".xlsx") || lower.endsWith(".csv") || lower.endsWith(".tsv"))
    return <IconFileTypeXls size={size} stroke={1.7} className={`${cls} tabler-icon--xls`} />;
  if (lower.endsWith(".ppt") || lower.endsWith(".pptx"))
    return <IconFileTypePpt size={size} stroke={1.7} className={`${cls} tabler-icon--ppt`} />;
  if (lower.endsWith(".md") || lower.endsWith(".txt") || lower.endsWith(".json"))
    return <IconFileText size={size} stroke={1.7} className={`${cls} tabler-icon--text`} />;
  return <IconFile size={size} stroke={1.7} className={cls} />;
}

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

    // 1. Transition to progress view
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

    // 1. Transition from pill to progress view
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

  const pickerHasQuery = pickerSearchQuery.trim() !== "";

  return (
    <div className={`mo-wrapper ${state !== "idle" ? "mo-wrapper--active" : ""}`}>
      {/* ── Header: mode, document context, close ── */}
      <div className="mo-top-bar">
        <div className="cmd-mode cmd-mode--ai">
          <IconMessageCircle size={13} stroke={1.8} />
          <span>AI</span>
        </div>
        {activeFile && (
          <div className="mo-doc-chip" title={activeFile.path}>
            <DocTypeIcon name={activeFile.name} size={13} />
            <span className="mo-doc-name">{activeFile.name}</span>
            <button
              type="button"
              className="mo-doc-clear"
              onClick={handleClearActiveFile}
              title="Remove document"
            >
              <IconX size={12} stroke={1.8} />
            </button>
          </div>
        )}
        <div className="mo-header-spacer" />
        <ThemeToggle />
        <button type="button" className="icon-btn" onClick={onClose} title="Close (Esc)">
          <IconX size={15} stroke={1.7} />
        </button>
      </div>

      {/* ── 0. DOCUMENT PICKER ── */}
      {state === "file-picker" && (
        <div className="mo-panel mo-picker">
          <div className="mo-panel-head">
            <div className="mo-panel-title">Analyze a document</div>
            <div className="mo-panel-sub">
              Choose a file from your computer, a recent document, or search your files. Supports PDF, DOCX, PPTX, XLSX, TXT, Markdown, and code.
            </div>
          </div>

          <div className="mo-picker-actions">
            <button type="button" className="btn btn--secondary" onClick={handleBrowseNative}>
              <IconFolderOpen size={14} stroke={1.7} />
              <span>Browse files</span>
            </button>
            <div className="mo-picker-search">
              <IconSearch size={14} stroke={1.7} />
              <input
                ref={pickerInputRef}
                className="mo-picker-search-input"
                placeholder="Search local documents"
                value={pickerSearchQuery}
                onChange={(e) => setPickerSearchQuery(e.target.value)}
              />
              {isSearchingPicker && <div className="spinner spinner--sm" />}
            </div>
          </div>

          {pickerHasQuery ? (
            pickerResults.length > 0 ? (
              <>
                <div className="mo-panel-label">Matching documents</div>
                <div className="mo-picker-list">
                  {pickerResults.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className="mo-list-item"
                      onClick={() => handleSelectFileItem(item.path || item.target || "", item.title)}
                    >
                      <span className="mo-list-icon">
                        <DocTypeIcon name={item.title || item.path || ""} />
                      </span>
                      <span className="mo-list-info">
                        <span className="mo-list-name">{item.title}</span>
                        <span className="mo-list-sub">{item.path || item.sub}</span>
                      </span>
                      <span className="mo-list-meta">Open</span>
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <div className="mo-empty">
                <div className="mo-empty-title">{isSearchingPicker ? "Searching…" : "No matching documents"}</div>
                <div className="mo-empty-sub">
                  {isSearchingPicker ? "Looking for local files." : `No local files match "${pickerSearchQuery.trim()}". Try another search or browse your computer.`}
                </div>
              </div>
            )
          ) : recentDocs.length > 0 ? (
            <>
              <div className="mo-panel-label">Recent documents</div>
              <div className="mo-picker-list">
                {recentDocs.map((doc, idx) => (
                  <button
                    key={doc.path + idx}
                    type="button"
                    className="mo-list-item"
                    onClick={() => handleSelectFileItem(doc.path, doc.name)}
                  >
                    <span className="mo-list-icon">
                      <DocTypeIcon name={doc.name || doc.path} />
                    </span>
                    <span className="mo-list-info">
                      <span className="mo-list-name">{doc.name}</span>
                      <span className="mo-list-sub">{doc.path}</span>
                    </span>
                    <span className="mo-list-meta">{formatSize(doc.size_bytes)}</span>
                  </button>
                ))}
              </div>
            </>
          ) : (
            <div className="mo-empty">
              <div className="mo-empty-title">No recent documents</div>
              <div className="mo-empty-sub">Search for a file above, or browse your computer to pick a document.</div>
            </div>
          )}

          <div className="mo-panel-foot">
            <button type="button" className="btn btn--ghost" onClick={() => setState("idle")}>
              Back
            </button>
          </div>
        </div>
      )}

      {/* ── 1. IDLE: Command bar + quick actions ── */}
      {state === "idle" && (
        <div className="mo-idle-stage">
          <div className="cmd-bar">
            <div className="omega-input-wrap">
              <input
                ref={inputRef}
                className="cmd-input"
                value={inputVal}
                onChange={(e) => setInputVal(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder={
                  activeFile
                    ? `Ask a question about ${activeFile.name}`
                    : "Ask anything, or \u201Csummarize this file\u201D"
                }
                spellCheck={false}
                autoFocus
              />
            </div>

            {inputVal.trim() !== "" && (
              <button
                type="button"
                className="icon-btn"
                onClick={() => {
                  setInputVal("");
                  inputRef.current?.focus();
                }}
                title="Clear prompt"
              >
                <IconX size={14} stroke={1.7} />
              </button>
            )}

            <button
              type="button"
              className={`icon-btn icon-btn--primary ${inputVal.trim() ? "is-ready" : ""}`}
              onClick={() => handleSubmit()}
              disabled={!inputVal.trim()}
              title="Send to Omega AI (Enter)"
            >
              <IconArrowUp size={15} stroke={1.9} />
            </button>
          </div>

          {!backendUp && (
            <div className="notice">
              <div className="notice-title">
                <span className="status-dot status-dot--offline" />
                <span>Local service offline</span>
              </div>
              <div className="notice-body">
                AI requests and document analysis need the Omega backend. Omega is trying to reconnect.
              </div>
            </div>
          )}

          {ollamaStatus && ollamaStatus.status !== "ready" && (
            <div className="notice notice--warn" role="status">
              <div className="notice-title">
                <IconAlertTriangle size={14} stroke={1.7} />
                <span>{ollamaStatus.message}</span>
              </div>
              <div className="notice-body">{ollamaStatus.instructions}</div>
            </div>
          )}

          <div className="mo-panel mo-suggestions">
            <div className="mo-panel-label">
              {activeFile ? "Document actions" : "Quick actions"}
            </div>
            <div className="mo-action-list">
              {activeFile ? (
                <>
                  <button
                    type="button"
                    className="mo-action-row mo-action-row--primary"
                    onClick={() => runDocumentAnalysis(activeFile, "analyze", "")}
                  >
                    <span className="mo-action-icon"><IconFileSearch size={15} stroke={1.7} /></span>
                    <span className="mo-action-text">
                      <span className="mo-action-title">Analyze {activeFile.name}</span>
                      <span className="mo-action-sub">Overview, key points, and structure</span>
                    </span>
                    <IconArrowRight size={14} stroke={1.7} className="mo-action-arrow" />
                  </button>
                  <button
                    type="button"
                    className="mo-action-row"
                    onClick={() => runDocumentAnalysis(activeFile, "summarize", "")}
                  >
                    <span className="mo-action-icon"><IconAlignLeft size={15} stroke={1.7} /></span>
                    <span className="mo-action-text">
                      <span className="mo-action-title">Summarize</span>
                      <span className="mo-action-sub">Short summary of the document</span>
                    </span>
                    <IconArrowRight size={14} stroke={1.7} className="mo-action-arrow" />
                  </button>
                  <button
                    type="button"
                    className="mo-action-row"
                    onClick={() => runDocumentAnalysis(activeFile, "explain", "Explain technical terminology")}
                  >
                    <span className="mo-action-icon"><IconBook2 size={15} stroke={1.7} /></span>
                    <span className="mo-action-text">
                      <span className="mo-action-title">Explain technical terms</span>
                      <span className="mo-action-sub">Plain-language explanations of complex terms</span>
                    </span>
                    <IconArrowRight size={14} stroke={1.7} className="mo-action-arrow" />
                  </button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    className="mo-action-row mo-action-row--primary"
                    onClick={() => {
                      setCurrentAction("analyze");
                      setState("file-picker");
                    }}
                  >
                    <span className="mo-action-icon"><IconFileSearch size={15} stroke={1.7} /></span>
                    <span className="mo-action-text">
                      <span className="mo-action-title">Analyze a document</span>
                      <span className="mo-action-sub">Summarize, explain, or ask questions about a file</span>
                    </span>
                    <IconArrowRight size={14} stroke={1.7} className="mo-action-arrow" />
                  </button>
                  {AI_SUGGESTIONS.slice(0, 4).map((sug) => (
                    <button
                      key={sug}
                      type="button"
                      className="mo-action-row"
                      onClick={() => {
                        setInputVal(sug);
                        handleSubmit(sug);
                      }}
                    >
                      <span className="mo-action-icon"><IconMessageCircle size={15} stroke={1.7} /></span>
                      <span className="mo-action-text">
                        <span className="mo-action-title">{sug}</span>
                      </span>
                      <IconArrowRight size={14} stroke={1.7} className="mo-action-arrow" />
                    </button>
                  ))}
                </>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ── 2. THINKING / PROGRESS ── */}
      {(state === "morphing-to-orb" || state === "thinking") && (
        <div className="mo-panel mo-thinking">
          <div className="mo-thinking-query">
            <span className="mo-thinking-label">{activeFile ? "Document" : "Prompt"}</span>
            <span className="mo-thinking-text">{activeQuery}</span>
          </div>
          <div className="mo-progress" aria-hidden="true">
            <div className="mo-progress-bar" />
          </div>
          <div className="mo-thinking-status">
            <span className="mo-status-dot" />
            <span className="mo-status-label">
              {progressLabel || `${STATUS_LABELS[statusIndex]}…`}
            </span>
          </div>
        </div>
      )}

      {/* ── 3. ANSWER CARD ── */}
      {(state === "morphing-to-card" || state === "card") && (
        <div className="mo-card-stage">
          <div className="mo-answer-card">
            <div className="mo-card-header">
              <div className="mo-card-heading">
                <div className="mo-card-query">
                  <span className="mo-card-kicker">
                    {plan ? "Action" : activeFile ? ACTION_LABELS[currentAction] || "Document" : "Answer"}
                  </span>
                  <span className="mo-card-query-text">{activeQuery}</span>
                </div>
                {activeFile && (
                  <div className="mo-card-file" title={activeFile.path}>
                    <DocTypeIcon name={activeFile.name} size={13} />
                    <span>{activeFile.name}</span>
                  </div>
                )}
              </div>
              <button
                type="button"
                className="icon-btn"
                onClick={onClose}
                title="Close analysis (Esc)"
              >
                <IconX size={14} stroke={1.7} />
              </button>
            </div>

            <div className="mo-card-body">
              {errorMsg ? (
                <div className="mo-error-box">
                  <div className="mo-error-title">
                    <IconAlertTriangle size={14} stroke={1.7} />
                    <span>{activeFile ? "Analysis failed" : "Request failed"}</span>
                  </div>
                  <div className="mo-error-msg">{errorMsg}</div>
                  {activeFile && (
                    <div className="mo-error-actions">
                      <button
                        type="button"
                        className="btn btn--secondary"
                        onClick={() => runDocumentAnalysis(activeFile, currentAction, "")}
                      >
                        Retry analysis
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
                        : "Needs confirmation"}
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
                            {!outcome ? "Pending" : outcome.status === "executed" ? "Done" : "Failed"}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  <div className="mo-plan-actions">
                    <button type="button" className="btn btn--ghost" onClick={handleNewQuestion}>
                      Cancel
                    </button>
                    {planOutcomes.length === 0 ? (
                      <button
                        type="button"
                        className="btn btn--primary"
                        onClick={handleRunConfirmedPlan}
                        disabled={planRunning}
                      >
                        {planRunning ? "Running…" : "Run plan"}
                      </button>
                    ) : (
                      <button type="button" className="btn btn--primary" onClick={onClose}>
                        Done
                      </button>
                    )}
                  </div>
                </div>
              ) : (
                <MarkdownRenderer text={answerText} isStreaming={isStreaming} />
              )}
            </div>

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
                    placeholder={`Ask a follow-up about ${activeFile.name}`}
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
                    <IconArrowUp size={14} stroke={1.9} />
                  </button>
                </div>
              </div>
            )}

            <div className="mo-card-footer">
              <button
                type="button"
                className="mo-footer-btn"
                onClick={handleNewQuestion}
                title="Start a new analysis"
              >
                <IconPlus size={13} stroke={1.8} />
                <span>New question</span>
              </button>

              <div className="mo-footer-spacer" />

              {answerText && !plan && (
                <button
                  type="button"
                  className="mo-footer-btn"
                  onClick={handleCopy}
                  title="Copy analysis to clipboard"
                >
                  <IconCopy size={13} stroke={1.7} />
                  <span>{copied ? "Copied" : "Copy"}</span>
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
