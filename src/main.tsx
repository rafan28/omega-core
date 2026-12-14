import { useEffect, useRef, useState, useCallback, useMemo } from "react";
import { createRoot } from "react-dom/client";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import {
  setApiKey, health, search, launchItem,
  warmBackend, fetchSuggestions,
} from "./api";
import type { SearchItem, HotkeyConfig, InteractionMode, WebSuggestion, ActiveFileContext } from "./types";
import { MorphOrb } from "./components/MorphOrb";
import { HandoffBeam, type BeamPhase } from "./components/handoff-beam";
import { WorkspaceView, type WorkspaceSubView } from "./components/WorkspaceView";
import {
  IconFileTypePdf,
  IconFileTypeDoc,
  IconFileTypeXls,
  IconFileTypePpt,
  IconFileText,
  IconFile,
  IconFolder,
  IconWorld,
  IconClock,
  IconSettings,
  IconBolt,
  IconLayoutDashboard,
  IconAppWindow,
  IconSparkles,
  IconSearch,
  IconBookmark,
} from "@tabler/icons-react";

export default function App() {
  const [mode, setMode] = useState<InteractionMode>("launcher");
  const [query, setQuery] = useState("");
  const [aiInitialQuery, setAiInitialQuery] = useState("");
  const [activeFileContext, setActiveFileContext] = useState<ActiveFileContext | null>(null);
  const [initialAction, setInitialAction] = useState<"analyze" | "summarize" | "explain" | null>(null);
  const [backendUp, setBackendUp] = useState(true);
  const [isLaunchingWeb, setIsLaunchingWeb] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [audioAnalyser, setAudioAnalyser] = useState<AnalyserNode | null>(null);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [toast, setToast] = useState("");
  const [hotkeyConfig, setHotkeyConfig] = useState<HotkeyConfig>({
    hotkey: "Ctrl+Space",
    hotkey_fallback: "Ctrl+Alt+Space",
    hotkey_web: "Ctrl+Shift+Space",
    hotkey_web_fallback: "Ctrl+Shift+Alt+Space",
    double_press_ms: 300,
  });

  // ── Omnibox Autocomplete & Search State ──────────────────────────
  const [webSuggestions, setWebSuggestions] = useState<WebSuggestion[]>([]);
  const [launcherResults, setLauncherResults] = useState<SearchItem[]>([]);
  const [workspaceViewConfig, setWorkspaceViewConfig] = useState<{
    isOpen: boolean;
    view: WorkspaceSubView;
    name?: string;
  } | null>(null);
  const workspaceViewConfigRef = useRef(workspaceViewConfig);
  workspaceViewConfigRef.current = workspaceViewConfig;
  const [selectedIndex, setSelectedIndex] = useState<number>(-1);
  const [inlineSuffix, setInlineSuffix] = useState<string>("");
  const [isFetchingSuggestions, setIsFetchingSuggestions] = useState<boolean>(false);
  const [isDropdownDismissed, setIsDropdownDismissed] = useState<boolean>(false);

  const inputRef = useRef<HTMLInputElement>(null);
  const shellRef = useRef<HTMLDivElement>(null);
  const lastOverlayHeightRef = useRef<number>(124);
  const abortControllerRef = useRef<AbortController | null>(null);
  const lastSpaceTimeRef = useRef<number>(0);

  const webDebounceRef = useRef<number>();
  const webReqIdRef = useRef<number>(0);
  const suggestionsCache = useRef<Map<string, WebSuggestion[]>>(new Map());
  const launcherCache = useRef<Map<string, SearchItem[]>>(new Map());
  const userTypedWebQueryRef = useRef<string>("");

  const audioCtxRef = useRef<AudioContext | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const speechRecRef = useRef<any>(null);

  // ── HandoffBeam Phase ─────────────────────────────────────────────
  const beamPhase: BeamPhase = useMemo(() => {
    if (isListening) return "listening";
    if (isSpeaking) return "speaking";
    if (isLaunchingWeb || isFetchingSuggestions) return "thinking";
    return "idle";
  }, [isListening, isSpeaking, isLaunchingWeb, isFetchingSuggestions]);

  // ── boot & listeners ──────────────────────────────────────────────
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.has("demo")) document.body.classList.add("demo");

    let overlayVisible = true;
    let backendUpLocal = false;
    let lastHealthCheck = Date.now();

    let unlisten: (() => void) | undefined;
    let disposed = false;

    (async () => {
      try {
        unlisten = await listen<string>("mode-changed", (event) => {
          const m = event.payload;
          if (m === "launcher") {
            lastOverlayHeightRef.current = 124;
            setMode("launcher");
            setQuery("");
            userTypedWebQueryRef.current = "";
            setWebSuggestions([]);
            setLauncherResults([]);
            setInlineSuffix("");
            setSelectedIndex(-1);
            setIsDropdownDismissed(false);
            workspaceViewConfigRef.current = null;
            setWorkspaceViewConfig(null);
            setTimeout(() => inputRef.current?.focus(), 10);
          } else if (m === "web") {
            lastOverlayHeightRef.current = 124;
            setMode("web");
            setQuery("");
            userTypedWebQueryRef.current = "";
            setWebSuggestions([]);
            setLauncherResults([]);
            setInlineSuffix("");
            setSelectedIndex(-1);
            setIsDropdownDismissed(false);
            workspaceViewConfigRef.current = null;
            setWorkspaceViewConfig(null);
            setTimeout(() => inputRef.current?.focus(), 10);
          } else if (m === "ai") {
            setMode("ai");
            setQuery("");
            setWebSuggestions([]);
            setLauncherResults([]);
            setInlineSuffix("");
            setSelectedIndex(-1);
            setIsDropdownDismissed(false);
            workspaceViewConfigRef.current = null;
            setWorkspaceViewConfig(null);
            setTimeout(() => inputRef.current?.focus(), 10);
          } else if (m === "hidden") {
            lastOverlayHeightRef.current = 124;
            setQuery("");
            setMode("launcher");
            setWebSuggestions([]);
            setLauncherResults([]);
            setInlineSuffix("");
            setSelectedIndex(-1);
            setIsLaunchingWeb(false);
            setIsDropdownDismissed(false);
            workspaceViewConfigRef.current = null;
            setWorkspaceViewConfig(null);
            clearTimeout(webDebounceRef.current);
          }
          overlayVisible = m !== "hidden";
          if (m !== "hidden") {
            requestAnimationFrame(() => {
              requestAnimationFrame(() => {
                invoke("reveal_overlay").catch(() => { });
              });
            });
          }
          if (overlayVisible && (!backendUpLocal || Date.now() - lastHealthCheck > 15000)) {
            lastHealthCheck = Date.now();
            health().then((ok) => { backendUpLocal = ok; setBackendUp(ok); });
          }
        });
      } catch {
        // running outside Tauri in browser
      }

      if (!disposed) {
        // Wait for two paint frames so WebView2 composites the transparent pill before revealing
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            invoke("app_ready").catch(() => { });
          });
        });
      }

      const [keyRes, hkRes, errRes] = await Promise.allSettled([
        invoke<string>("get_api_key"),
        invoke<HotkeyConfig>("get_hotkey_config"),
        invoke<string | null>("get_backend_status"),
      ]);

      if (keyRes.status === "fulfilled" && keyRes.value) setApiKey(keyRes.value);
      if (hkRes.status === "fulfilled" && hkRes.value) setHotkeyConfig(hkRes.value);
      if (errRes.status === "fulfilled" && errRes.value) showToast(errRes.value, 7000);

      const urlKey = params.get("key");
      if (urlKey) setApiKey(urlKey);

      warmBackend();
      const initialOk = await health();
      backendUpLocal = initialOk;
      lastHealthCheck = Date.now();
      setBackendUp(initialOk);
      if (!initialOk) {
        try {
          const delayedErr = await invoke<string | null>("get_backend_status");
          if (delayedErr) showToast(delayedErr, 7000);
        } catch { /* dev in browser */ }
      }
    })();

    inputRef.current?.focus();
    const t = setInterval(async () => {
      // Skip periodic health requests while the overlay is hidden and backend is already healthy
      if (!overlayVisible && backendUpLocal) return;
      lastHealthCheck = Date.now();
      const ok = await health();
      backendUpLocal = ok;
      setBackendUp(ok);
    }, 15000);
    return () => {
      disposed = true;
      clearInterval(t);
      if (unlisten) unlisten();
      stopVoiceInput();
    };
  }, []);

  const showToast = useCallback((msg: string, duration?: number) => {
    setToast(msg);
    const ms = duration ?? (msg.includes("\n") || msg.length > 40 ? 5500 : 2800);
    setTimeout(() => setToast(""), ms);
  }, []);

  const stopVoiceInput = useCallback(() => {
    if (speechRecRef.current) {
      try { speechRecRef.current.stop(); } catch { /* ignore */ }
      speechRecRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((track) => track.stop());
      mediaStreamRef.current = null;
    }
    if (audioCtxRef.current) {
      try { audioCtxRef.current.close(); } catch { /* ignore */ }
      audioCtxRef.current = null;
    }
    setAudioAnalyser(null);
    setIsListening(false);
  }, []);

  const hide = useCallback(() => {
    stopVoiceInput();
    if (workspaceViewConfigRef.current) {
      workspaceViewConfigRef.current = null;
      setWorkspaceViewConfig(null);
    }
    try {
      invoke("hide_overlay");
    } catch {
      /* dev in browser */
    }
  }, [stopVoiceInput]);

  // Global Escape key handler and window focus recovery
  useEffect(() => {
    const handleGlobalKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        if (workspaceViewConfigRef.current?.isOpen) {
          workspaceViewConfigRef.current = null;
          setWorkspaceViewConfig(null);
          return;
        }
        hide();
      }
    };
    const handleWindowFocus = () => {
      inputRef.current?.focus();
    };
    window.addEventListener("keydown", handleGlobalKeyDown, true);
    window.addEventListener("focus", handleWindowFocus);
    return () => {
      window.removeEventListener("keydown", handleGlobalKeyDown, true);
      window.removeEventListener("focus", handleWindowFocus);
    };
  }, [hide]);

  const switchToMode = useCallback((newMode: InteractionMode) => {
    stopVoiceInput();
    setWorkspaceViewConfig(null);
    setMode(newMode);
    setQuery("");
    setWebSuggestions([]);
    setLauncherResults([]);
    setInlineSuffix("");
    setSelectedIndex(-1);
    setIsDropdownDismissed(false);
    userTypedWebQueryRef.current = "";
    clearTimeout(webDebounceRef.current);
    try {
      invoke("set_shell_mode", { mode: newMode });
    } catch { /* dev in browser */ }
    setTimeout(() => inputRef.current?.focus(), 10);
  }, [stopVoiceInput]);

  const updateInlineSuffix = (typedText: string, list: WebSuggestion[]) => {
    if (!list || list.length === 0 || !typedText) {
      setInlineSuffix("");
      return;
    }
    const cleanTyped = typedText.toLowerCase();
    const top = list[0];
    if (!top || !top.is_strong_match) {
      setInlineSuffix("");
      return;
    }
    const candidates = [top.domain, top.title].filter(Boolean) as string[];
    for (const cand of candidates) {
      if (cand.toLowerCase().startsWith(cleanTyped) && cand.length > typedText.length) {
        setInlineSuffix(cand.slice(typedText.length));
        return;
      }
    }
    setInlineSuffix("");
  };

  const onQueryChange = (text: string) => {
    console.log(`[OMEGA SEARCH] onQueryChange fired: "${text}" | current mode: ${mode}`);
    setQuery(text);
    setIsDropdownDismissed(false);

    if (workspaceViewConfigRef.current) {
      workspaceViewConfigRef.current = null;
      setWorkspaceViewConfig(null);
    }

    if (mode === "ai") {
      return;
    }

    userTypedWebQueryRef.current = text;
    setSelectedIndex(-1);

    const clean = text.trim();
    if (!clean) {
      clearTimeout(webDebounceRef.current);
      setWebSuggestions([]);
      setLauncherResults([]);
      setInlineSuffix("");
      return;
    }

    if (mode === "web") {
      const cached = suggestionsCache.current.get(clean.toLowerCase());
      if (cached) {
        console.log(`[OMEGA SEARCH] suggestions cache hit for "${clean}": ${cached.length} items`);
        setWebSuggestions(cached);
        updateInlineSuffix(text, cached);
        return;
      }
    } else {
      const cached = launcherCache.current.get(clean.toLowerCase());
      if (cached) {
        console.log(`[OMEGA SEARCH] launcher cache hit for "${clean}": ${cached.length} items`);
        setLauncherResults(cached);
        setInlineSuffix("");
        return;
      }
    }

    clearTimeout(webDebounceRef.current);
    const reqId = ++webReqIdRef.current;

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    // Optimized 65ms debounce for snappy responsiveness with silent startup retry while backend boots
    webDebounceRef.current = window.setTimeout(async () => {
      setIsFetchingSuggestions(true);
      try {
        const maxAttempts = 8;
        for (let attempt = 0; attempt < maxAttempts; attempt++) {
          if (reqId !== webReqIdRef.current || controller.signal.aborted) return;
          try {
            if (mode === "web") {
              const list = await fetchSuggestions(clean, 6, controller.signal);
              if (reqId !== webReqIdRef.current) return;
              suggestionsCache.current.set(clean.toLowerCase(), list);
              setWebSuggestions(list);
              updateInlineSuffix(text, list);
              setBackendUp(true);
              return;
            } else {
              const results = await search(clean, "all", controller.signal);
              if (reqId !== webReqIdRef.current) return;
              launcherCache.current.set(clean.toLowerCase(), results);
              setLauncherResults(results);
              setInlineSuffix("");
              setBackendUp(true);
              return;
            }
          } catch (err: any) {
            if (err?.name === "AbortError" || controller.signal.aborted || reqId !== webReqIdRef.current) {
              return;
            }
            const msg = String(err?.message || err || "");
            const isConnErr =
              msg.includes("Failed to fetch") ||
              msg.includes("NetworkError") ||
              msg.includes("ECONNREFUSED") ||
              msg.includes("Load failed");
            if (!isConnErr || attempt === maxAttempts - 1) {
              console.warn(`[OMEGA SEARCH] provider error for "${clean}":`, err);
              if (reqId === webReqIdRef.current) {
                if (mode === "web") setWebSuggestions([]);
                else setLauncherResults([]);
                setInlineSuffix("");
              }
              return;
            }
            // Wait briefly for backend Stage B startup and retry smoothly
            await new Promise((res) => setTimeout(res, 250));
          }
        }
      } finally {
        if (reqId === webReqIdRef.current) {
          setIsFetchingSuggestions(false);
        }
      }
    }, 65);
  };

  // ── Voice Input & Audio Analyser ──────────────────────────────────
  const toggleVoiceInput = useCallback(async () => {
    if (isListening) {
      stopVoiceInput();
      return;
    }

    try {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        showToast("Voice input not supported in this browser");
        return;
      }

      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;

      const AudioContextClass = window.AudioContext || (window as any).webkitAudioContext;
      if (AudioContextClass) {
        const actx = new AudioContextClass();
        audioCtxRef.current = actx;
        const source = actx.createMediaStreamSource(stream);
        const node = actx.createAnalyser();
        node.fftSize = 256;
        source.connect(node);
        setAudioAnalyser(node);
      }

      setIsListening(true);

      const SpeechRecognitionClass = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      if (SpeechRecognitionClass) {
        const recog = new SpeechRecognitionClass();
        recog.continuous = false;
        recog.interimResults = true;
        recog.lang = "en-US";

        recog.onresult = (event: any) => {
          let transcript = "";
          for (let i = 0; i < event.results.length; i++) {
            transcript += event.results[i][0].transcript;
          }
          if (transcript) {
            onQueryChange(transcript);
          }
        };

        recog.onend = () => {
          stopVoiceInput();
        };

        recog.onerror = (e: any) => {
          console.warn("Speech recognition notice:", e);
          stopVoiceInput();
        };

        recog.start();
        speechRecRef.current = recog;
      }
    } catch (err) {
      console.warn("Microphone access failed:", err);
      showToast(err instanceof Error ? err.message : "Microphone permission denied");
      stopVoiceInput();
    }
  }, [isListening, onQueryChange, showToast, stopVoiceInput]);

  // ── Web Search submit ─────────────────────────────────────────────
  const handleWebSearchSubmit = useCallback(async (target?: WebSuggestion | string) => {
    stopVoiceInput();
    let queryToOpen = "";
    if (typeof target === "object" && target !== null) {
      queryToOpen = target.url || target.query;
    } else {
      queryToOpen = (target ?? query).trim();
    }
    if (!queryToOpen) {
      return;
    }
    setIsLaunchingWeb(true);
    try {
      await invoke("open_search_query", { query: queryToOpen });
    } catch (e) {
      setIsLaunchingWeb(false);
      showToast(e instanceof Error ? e.message : "Failed to open search");
    }
  }, [query, showToast, stopVoiceInput]);

  const isActivatingRef = useRef(false);

  const activateItem = useCallback(async (item: SearchItem) => {
    if (isActivatingRef.current) return;
    isActivatingRef.current = true;
    setTimeout(() => { isActivatingRef.current = false; }, 350);

    stopVoiceInput();
    if (item.type === "ai") {
      const action = item.action as "analyze" | "summarize" | "explain" | undefined;
      if (action === "analyze" || action === "summarize" || action === "explain") {
        if (item.path) {
          setActiveFileContext({
            path: item.path,
            name: item.file_name || item.title,
          });
          setInitialAction(action);
          setAiInitialQuery("");
          switchToMode("ai");
          return;
        } else {
          setActiveFileContext(null);
          setInitialAction(action);
          setAiInitialQuery("");
          switchToMode("ai");
          return;
        }
      }
      setAiInitialQuery(item.command || item.title || query);
      switchToMode("ai");
      return;
    }

    if (item.type === "history") {
      setQuery(item.command || item.title);
      return;
    }

    if (item.type === "settings" && item.command === "__toggle_autostart__") {
      try {
        const enabled = await invoke<boolean>("toggle_autostart");
        showToast(
          enabled
            ? "Windows startup enabled: Omega will launch automatically on sign-in."
            : "Windows startup disabled.",
          3200
        );
      } catch (e) {
        showToast(`Could not update startup setting: ${String(e)}`, 4000);
      }
      return;
    }

    if (item.type === "workspace") {
      const rawCmd = item.command || "";
      if (item.id === "ws_cmd_capture_preview" || rawCmd === "__capture_preview__") {
        setWorkspaceViewConfig({ isOpen: true, view: "preview" });
        setIsDropdownDismissed(false);
        return;
      }
      if (item.id === "ws_cmd_create" || rawCmd === "__create_workspace__") {
        setWorkspaceViewConfig({ isOpen: true, view: "editor" });
        setIsDropdownDismissed(false);
        return;
      }
      if (item.id === "ws_cmd_list" || rawCmd === "__list_workspaces__") {
        setWorkspaceViewConfig({ isOpen: true, view: "list" });
        setIsDropdownDismissed(false);
        return;
      }
      if (rawCmd.startsWith("__save_workspace__:")) {
        const wsName = rawCmd.split(":")[1];
        setWorkspaceViewConfig({ isOpen: true, view: "preview", name: wsName });
        setIsDropdownDismissed(false);
        return;
      }
      const wsName = item.target || (rawCmd.startsWith("__restore__:") ? rawCmd.split(":")[1] : item.title);
      setWorkspaceViewConfig({ isOpen: true, view: "progress", name: wsName });
      setIsDropdownDismissed(false);
      return;
    }

    console.log(`[OMEGA EXECUTE] ID: ${item.id} | Type: ${item.type} | Title: "${item.title}" | Path: "${item.path}" | Target: "${item.target}"`);

    // Hide overlay immediately so UI returns instantly to desktop without lag
    hide();

    // 1. Try Native Windows process execution via Tauri IPC
    let handledNatively = false;
    try {
      const msg = await invoke<string>("open_local_item", {
        id: item.id || "",
        title: item.title || "",
        itemType: item.type || "file",
        path: item.path || "",
        target: item.target || "",
        command: item.command || "",
      });
      console.log(`[OMEGA EXECUTE] Native launch succeeded: ${msg}`);
      handledNatively = true;
      // Record usage in Python backend asynchronously without re-executing file opening
      launchItem({ ...item, record_only: true } as any).catch(() => { });
    } catch (tauriErr) {
      console.warn(`[OMEGA EXECUTE] Tauri native launch error / non-desktop:`, tauriErr);
      const errStr = String(tauriErr);
      // If error is an explicit missing file or execution error from Tauri, show it immediately
      if (errStr.includes("does not exist") || errStr.includes("Failed") || errStr.includes("No valid path")) {
        showToast(errStr);
        return;
      }
    }

    // 2. If not handled natively (e.g. browser environment), fallback to Python backend launch endpoint
    if (!handledNatively) {
      try {
        const res = await launchItem(item);
        console.log(`[OMEGA EXECUTE] Backend launch response:`, res);
        if (!res.success) {
          showToast(res.message ?? `Could not open ${item.title}`);
        }
      } catch (e) {
        showToast(e instanceof Error ? e.message : "Launch failed");
      }
    }
  }, [showToast, hide, stopVoiceInput, switchToMode, query]);

  const startFileAnalysis = useCallback((item: SearchItem, action: "analyze" | "summarize" | "explain" = "analyze") => {
    const filePath = item.path || item.target || "";
    const fileName = item.title || (filePath ? filePath.split(/[/\\]/).pop() || "Document" : "Document");
    setActiveFileContext({
      path: filePath,
      name: fileName,
    });
    setInitialAction(action);
    setAiInitialQuery("");
    switchToMode("ai");
  }, [switchToMode]);

  const handleEnter = useCallback(async () => {
    stopVoiceInput();
    if (mode === "ai") {
      return;
    }

    const clean = query.trim();
    if (!clean) {
      // Empty input: do NOTHING. Never switch to AI mode.
      return;
    }

    if (mode === "web") {
      // 1. If an item is explicitly selected in the dropdown:
      if (selectedIndex >= 0 && webSuggestions[selectedIndex]) {
        const selectedItem = webSuggestions[selectedIndex];
        if (selectedItem.type === "app") {
          await activateItem({
            id: selectedItem.id || `app_${selectedItem.title}`,
            title: selectedItem.title,
            type: "app",
            sub: selectedItem.sub || "Application",
            path: selectedItem.path,
            command: selectedItem.command,
            target: selectedItem.target,
          });
          return;
        }
        await handleWebSearchSubmit(selectedItem);
        return;
      }

      // 2. If NO item is manually selected (selectedIndex === -1):
      // Check if top suggestion represents a strong URL/history match or strong app match
      const top = webSuggestions[0];
      if (top && top.is_strong_match && top.url) {
        await handleWebSearchSubmit(top);
        return;
      }

      if (top && top.type === "app" && top.is_strong_match) {
        await activateItem({
          id: top.id || `app_${top.title}`,
          title: top.title,
          type: "app",
          sub: top.sub || "Application",
          path: top.path,
          command: top.command,
          target: top.target,
        });
        return;
      }

      // 3. Otherwise: Submit complete query (direct URL or Google Search)
      await handleWebSearchSubmit(clean);
      return;
    }

    // Mode is "launcher" (Universal Search)
    if (selectedIndex >= 0 && launcherResults[selectedIndex]) {
      await activateItem(launcherResults[selectedIndex]);
      return;
    }

    // If no manual selection, launch top matched item if available
    if (launcherResults.length > 0) {
      await activateItem(launcherResults[0]);
      return;
    }

    // Check for workspace command fast-path in Universal Search
    const lowerClean = clean.toLowerCase();
    const saveMatch = lowerClean.match(/^(?:save|snapshot|capture)(?:\s+(?:my|the|current))?\s+(?:desktop|workspace|state)(?:\s+as\s+(\w[\w\s-]*))?$/i) ||
      lowerClean.match(/^save(?:\s+current)?\s+(?:workspace|state)(?:\s+as)?\s+(\w[\w\s-]*)$/i);
    if (saveMatch) {
      const wsName = (saveMatch[1] || `workspace_${new Date().toISOString().slice(0, 10)}`).trim();
      setWorkspaceViewConfig({ isOpen: true, view: "preview", name: wsName });
      setIsDropdownDismissed(false);
      return;
    }

    const listMatch = lowerClean.match(/^(?:show|list|get)?\s*(?:all\s+|my\s+)?workspaces$/i) || lowerClean === "workspaces";
    if (listMatch) {
      setWorkspaceViewConfig({ isOpen: true, view: "list" });
      setIsDropdownDismissed(false);
      return;
    }

    const restoreMatch = lowerClean.match(/^(?:restore|launch|open)(?:\s+(?:my|the))?(?:\s+workspace)?\s+(\w[\w\s-]*?)(?:\s+workspace)?$/i) ||
      lowerClean.match(/^(\w[\w\s-]*?)\s+workspace$/i);
    if (restoreMatch) {
      const wsName = restoreMatch[1].trim();
      if (wsName && wsName !== "workspace" && wsName !== "desktop" && wsName !== "all") {
        setWorkspaceViewConfig({ isOpen: true, view: "progress", name: wsName });
        setIsDropdownDismissed(false);
        return;
      }
    }

    const deleteMatch = lowerClean.match(/^delete(?:\s+(?:my|the))?(?:\s+workspace)?\s+(\w[\w\s-]*?)(?:\s+workspace)?$/i);
    if (deleteMatch) {
      const wsName = deleteMatch[1].trim();
      if (wsName && wsName !== "workspace") {
        hide();
        try {
          const res = await launchItem({
            id: `ws_cmd_delete_${wsName}`,
            title: `Delete Workspace: ${wsName}`,
            type: "workspace",
            command: `__delete_workspace__:${wsName}`,
            target: wsName,
            sub: "Workspace Command",
          });
          showToast(res.message || `Workspace '${wsName}' deleted`);
        } catch (e) {
          showToast(e instanceof Error ? e.message : "Failed to delete workspace");
        }
        return;
      }
    }

    // Fallback in Universal Search: check if this is an AI question or task
    const isAiQuestion = lowerClean.startsWith("what ") ||
      lowerClean.startsWith("why ") ||
      lowerClean.startsWith("how ") ||
      lowerClean.startsWith("when ") ||
      lowerClean.startsWith("where ") ||
      lowerClean.startsWith("explain ") ||
      lowerClean.startsWith("summarize") ||
      lowerClean.startsWith("tell me ") ||
      lowerClean.startsWith("find what ") ||
      lowerClean.includes("?");

    if (isAiQuestion) {
      setAiInitialQuery(clean);
      switchToMode("ai");
      return;
    }

    // Never fallback to Google search in Universal Search
    console.log(`[OMEGA RESULT] Action: BLOCKED (No local match, browser fallback prohibited) | Query: "${clean}"`);
    showToast(`No local file, app, or command found for "${clean}"`);
  }, [mode, query, selectedIndex, webSuggestions, launcherResults, handleWebSearchSubmit, activateItem, stopVoiceInput, switchToMode, showToast]);

  // ── Keyboard handling ─────────────────────────────────────────────
  const onKey = (e: React.KeyboardEvent) => {
    // 1. Double-Space detection on EMPTY input to switch into AI Mode
    if (e.key === " " && mode !== "ai" && query.trim() === "") {
      const now = Date.now();
      const elapsed = now - lastSpaceTimeRef.current;
      if (elapsed >= 40 && elapsed <= 400) {
        e.preventDefault();
        lastSpaceTimeRef.current = 0;
        switchToMode("ai");
        return;
      }
      lastSpaceTimeRef.current = now;
      e.preventDefault();
      return;
    }

    if (e.key !== " ") {
      lastSpaceTimeRef.current = 0;
    }

    // 2. Escape handling: immediately closes overlay
    if (e.key === "Escape") {
      e.preventDefault();
      if (isListening) {
        stopVoiceInput();
        return;
      }
      hide();
      return;
    }

    // 3. Normal Search keyboard navigation & inline autocomplete
    if (mode !== "ai") {
      const currentList = mode === "web" ? webSuggestions : launcherResults;

      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (currentList.length === 0) return;
        const next = selectedIndex + 1 < currentList.length ? selectedIndex + 1 : -1;
        setSelectedIndex(next);
        if (next === -1) {
          setQuery(userTypedWebQueryRef.current);
          if (mode === "web") {
            updateInlineSuffix(userTypedWebQueryRef.current, webSuggestions);
          }
        } else {
          const item = currentList[next];
          const text = (item as WebSuggestion).query || item.title || (item as WebSuggestion).domain || "";
          setQuery(text);
          setInlineSuffix("");
        }
        return;
      }

      if (e.key === "ArrowUp") {
        e.preventDefault();
        if (currentList.length === 0) return;
        const prev = selectedIndex - 1 >= -1 ? selectedIndex - 1 : currentList.length - 1;
        setSelectedIndex(prev);
        if (prev === -1) {
          setQuery(userTypedWebQueryRef.current);
          if (mode === "web") {
            updateInlineSuffix(userTypedWebQueryRef.current, webSuggestions);
          }
        } else {
          const item = currentList[prev];
          const text = (item as WebSuggestion).query || item.title || (item as WebSuggestion).domain || "";
          setQuery(text);
          setInlineSuffix("");
        }
        return;
      }

      if (e.key === "Tab") {
        if (mode === "web" && inlineSuffix) {
          e.preventDefault();
          const accepted = query + inlineSuffix;
          setQuery(accepted);
          userTypedWebQueryRef.current = accepted;
          setInlineSuffix("");
          const cached = suggestionsCache.current.get(accepted.toLowerCase());
          if (cached) {
            setWebSuggestions(cached);
          }
          return;
        } else if (selectedIndex >= 0 && currentList[selectedIndex]) {
          e.preventDefault();
          const item = currentList[selectedIndex];
          const accepted = (item as WebSuggestion).query || item.title || (item as WebSuggestion).domain || "";
          setQuery(accepted);
          userTypedWebQueryRef.current = accepted;
          setInlineSuffix("");
          return;
        }
      }

      if (e.key === "Enter") {
        e.preventDefault();
        handleEnter();
        return;
      }
    }
  };

  const isAi = mode === "ai";

  const hasExpandedContent =
    !isAi &&
    (Boolean(workspaceViewConfig?.isOpen) ||
      (query.trim() !== "" &&
        !isDropdownDismissed &&
        (mode === "web" ? webSuggestions.length > 0 : launcherResults.length > 0)));

  // Dynamically update Tauri window height to fit ONLY visible content + shadow margin
  const syncOverlayHeight = (target: number) => {
    const clamped = Math.max(124, Math.min(680, Math.ceil(target)));
    if (Math.abs(clamped - lastOverlayHeightRef.current) < 4) return;
    lastOverlayHeightRef.current = clamped;
    invoke("set_overlay_height", { height: clamped }).catch(() => { });
  };

  useEffect(() => {
    if (mode === "ai") {
      syncOverlayHeight(600);
      return;
    }

    if (!hasExpandedContent && !workspaceViewConfig?.isOpen) {
      syncOverlayHeight(124);
      return;
    }

    // Measure actual visible DOM height after layout settles
    const raf = requestAnimationFrame(() => {
      const shellEl = shellRef.current;
      if (shellEl) {
        syncOverlayHeight(shellEl.offsetHeight + 44);
      } else {
        syncOverlayHeight(560);
      }
    });
    return () => cancelAnimationFrame(raf);
  }, [mode, hasExpandedContent, workspaceViewConfig?.isOpen]);

  // Smoothly track dropdown height changes (e.g. narrowing results 8 -> 2 -> 0) without keystroke stutter
  useEffect(() => {
    const el = shellRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    let timer: number | undefined;
    const ro = new ResizeObserver(() => {
      if (mode === "ai") return;
      if (!hasExpandedContent && !workspaceViewConfig?.isOpen) {
        syncOverlayHeight(124);
        return;
      }
      clearTimeout(timer);
      timer = window.setTimeout(() => {
        if (shellRef.current) {
          syncOverlayHeight(shellRef.current.offsetHeight + 44);
        }
      }, 45);
    });
    ro.observe(el);
    return () => {
      clearTimeout(timer);
      ro.disconnect();
    };
  }, [mode, hasExpandedContent, workspaceViewConfig?.isOpen]);

  console.log(`[OMEGA SEARCH] render -> mode: ${mode} | query: "${query}" | isAi: ${isAi} | isDropdownDismissed: ${isDropdownDismissed} | webCount: ${webSuggestions.length} | launcherCount: ${launcherResults.length} | hasExpandedContent: ${hasExpandedContent}`);

  return (
    <div
      className="stage"
      onClick={hide}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          hide();
        }
      }}
    >
      {isAi ? (
        <div className="palette palette--ai" onClick={(e) => e.stopPropagation()}>
          <MorphOrb
            onClose={hide}
            onSwitchToLauncher={() => {
              setAiInitialQuery("");
              setQuery("");
              setActiveFileContext(null);
              setInitialAction(null);
              switchToMode("launcher");
            }}
            initialQuery={aiInitialQuery || query}
            initialFile={activeFileContext}
            initialAction={initialAction}
            onSelectFile={(f) => setActiveFileContext(f)}
            onClearFile={() => {
              setActiveFileContext(null);
              setInitialAction(null);
            }}
            backendUp={backendUp}
            showToast={showToast}
          />
        </div>
      ) : (
        <div
          ref={shellRef}
          className="omega-shell"
          onClick={(e) => e.stopPropagation()}
        >
          {/* ─── COMMAND BAR / SEARCH PILL WITH 21ST.DEV HANDOFF BEAM ─── */}
          <HandoffBeam
            phase={beamPhase}
            analyser={audioAnalyser}
            radius={40}
            reach={13}
            intensity={0.76}
            palette={mode === "web" ? "emerald" : "ember"}
            className="omega-search-pill"
          >
            <div className="omega-search-row">
              <div className="omega-input-wrap">
                <input
                  ref={inputRef}
                  className="omega-search-input"
                  value={query}
                  placeholder={mode === "web" ? "Search Google or type a URL" : "Ask anything"}
                  onChange={(e) => onQueryChange(e.target.value)}
                  onKeyDown={onKey}
                  spellCheck={false}
                  autoFocus
                />
                {!isAi && inlineSuffix && mode === "web" && (
                  <div className="omega-inline-ghost-text" aria-hidden="true">
                    <span className="omega-invisible-prefix">{query}</span>
                    <span className="omega-ghost-suffix">{inlineSuffix}</span>
                  </div>
                )}
              </div>

              {query.trim() !== "" && (
                <button
                  type="button"
                  className="omega-clear-btn"
                  onClick={() => {
                    setQuery("");
                    setWebSuggestions([]);
                    setLauncherResults([]);
                    setInlineSuffix("");
                    setIsDropdownDismissed(false);
                    workspaceViewConfigRef.current = null;
                    setWorkspaceViewConfig(null);
                    inputRef.current?.focus();
                  }}
                  title="Clear query (Esc)"
                >
                  ✕
                </button>
              )}

              {/* Microphone Button (Circular Dark-Grey) */}
              <button
                type="button"
                className={`omega-circle-btn omega-circle-btn--mic ${isListening ? "omega-circle-btn--listening" : ""}`}
                onClick={toggleVoiceInput}
                title={isListening ? "Listening to microphone... Click to stop" : "Voice input"}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
                  <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
                  <line x1="12" y1="19" x2="12" y2="22" />
                </svg>
                {isListening && <span className="omega-voice-pulse-ring" />}
              </button>

              {/* Send Button (Circular Dark-Grey with Upward Arrow) */}
              <button
                type="button"
                className={`omega-circle-btn omega-circle-btn--send ${query.trim() ? "omega-circle-btn--send-active" : ""}`}
                onClick={() => handleEnter()}
                title="Search or Open (Enter)"
              >
                {(isLaunchingWeb || isFetchingSuggestions) ? (
                  <div className="omega-btn-spinner" />
                ) : (
                  <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                    <line x1="12" y1="19" x2="12" y2="5" />
                    <polyline points="5 12 12 5 19 12" />
                  </svg>
                )}
              </button>
            </div>
          </HandoffBeam>

          {/* ─── DROPDOWN PANEL FOR SUGGESTIONS / RESULTS (Expands Downwards) ─── */}
          {hasExpandedContent && (
            <div
              className={`omega-dropdown-panel ${workspaceViewConfig?.isOpen ? "omega-dropdown-panel--workspace" : ""}`}
              onMouseDown={(e) => e.preventDefault()}
            >
              {workspaceViewConfig?.isOpen ? (
                <WorkspaceView
                  initialView={workspaceViewConfig.view}
                  initialWorkspaceName={workspaceViewConfig.name}
                  onClose={() => {
                    setWorkspaceViewConfig(null);
                    inputRef.current?.focus();
                  }}
                  showToast={showToast}
                />
              ) : (
                <>
                  <div className="results web-suggestions">
                    {mode === "web" ? (
                      webSuggestions.map((item, i) => (
                        <div
                          key={(item.url || item.query || item.title) + i}
                          className={`result-item ${i === selectedIndex ? "result-item--selected" : ""}`}
                          onClick={() => {
                            if (item.type === "app") {
                              activateItem({
                                id: item.id || `app_${item.title}`,
                                title: item.title,
                                type: "app",
                                sub: item.sub || "Application",
                                path: item.path,
                                command: item.command,
                                target: item.target,
                              });
                            } else {
                              handleWebSearchSubmit(item);
                            }
                          }}
                          onMouseEnter={() => {
                            setSelectedIndex(i);
                          }}
                        >
                          <div className={`result-icon ${iconClassFor(item)}`}>
                            {renderItemIcon(item)}
                          </div>
                          <div className="result-text">
                            <div className="result-title">
                              {renderHighlightedSuggestion(item.title || item.query, userTypedWebQueryRef.current || query)}
                            </div>
                            {item.domain && (
                              <div className="result-sub">{item.domain}</div>
                            )}
                            {item.sub && !item.domain && (
                              <div className="result-sub">{item.sub}</div>
                            )}
                          </div>
                          <div className={`result-kind ${badgeClassFor(item.type)}`}>
                            {badgeLabelFor(item.type, "web")}
                          </div>
                          <div className="enter-hint">↵</div>
                        </div>
                      ))
                    ) : (
                      launcherResults.length > 0 ? (
                        launcherResults.map((item, i) => (
                          <div
                            key={item.id + i}
                            className={`result-item ${i === selectedIndex ? "result-item--selected" : ""}`}
                            onClick={() => activateItem(item)}
                            onMouseDown={(e) => {
                              e.preventDefault();
                              e.stopPropagation();
                              activateItem(item);
                            }}
                            onMouseEnter={() => {
                              setSelectedIndex(i);
                            }}
                          >
                            <div className={`result-icon ${iconClassFor(item)}`}>
                              {renderItemIcon(item)}
                            </div>
                            <div className="result-text">
                              <div className="result-title">
                                {renderHighlightedSuggestion(item.title, userTypedWebQueryRef.current || query)}
                              </div>
                              {item.sub && (
                                <div className="result-sub">{item.sub}</div>
                              )}
                            </div>
                            {item.type === "file" && (item.path || item.target) && (
                              <div
                                className="result-action-chips"
                                onClick={(e) => e.stopPropagation()}
                                onMouseDown={(e) => e.stopPropagation()}
                              >
                                <button
                                  type="button"
                                  className="result-action-chip"
                                  title={`Analyze ${item.title} with local AI`}
                                  onClick={() => startFileAnalysis(item, "analyze")}
                                >
                                  Analyze
                                </button>
                              </div>
                            )}
                            {item.type === "workspace" && (
                              <div
                                className="result-action-chips"
                                onClick={(e) => e.stopPropagation()}
                                onMouseDown={(e) => e.stopPropagation()}
                              >
                                <button
                                  type="button"
                                  className="result-action-chip"
                                  title={`Restore ${item.title}`}
                                  onClick={() => {
                                    setWorkspaceViewConfig({
                                      isOpen: true,
                                      view: "progress",
                                      name: item.target || item.title,
                                    });
                                  }}
                                >
                                  Restore
                                </button>
                                <button
                                  type="button"
                                  className="result-action-chip"
                                  title="Manage workspaces"
                                  onClick={() => {
                                    setWorkspaceViewConfig({ isOpen: true, view: "list" });
                                  }}
                                >
                                  Manage
                                </button>
                              </div>
                            )}
                            <div className={`result-kind ${badgeClassFor(item.type)}`}>
                              {badgeLabelFor(item.type, "launcher")}
                            </div>
                            <div className="enter-hint">↵</div>
                          </div>
                        ))
                      ) : (
                        <div className="omega-empty-state">
                          <div className="omega-empty-title">
                            {backendUp ? "No local results found" : "Omega backend offline"}
                          </div>
                          <div className="omega-empty-sub">
                            {backendUp
                              ? `No local files, folders, applications, or commands matched "${query}"`
                              : "Connecting to local desktop search service on port 8000..."}
                          </div>
                        </div>
                      )
                    )}
                  </div>

                  {/* ─── FOOTER (Keyboard hints bar) ─── */}
                  <div className="footer">
                    <div className="footer-hints">
                      <span className="footer-hint">
                        <kbd className="kbd">↑↓</kbd>
                        <span className="footer-hint-text">navigate</span>
                      </span>
                      {mode === "web" && inlineSuffix && (
                        <span className="footer-hint">
                          <kbd className="kbd">Tab</kbd>
                          <span className="footer-hint-text">autocomplete</span>
                        </span>
                      )}
                      <span className="footer-hint">
                        <kbd className="kbd">↵</kbd>
                        <span className="footer-hint-text">{mode === "web" ? "open / search" : "open"}</span>
                      </span>
                      <span className="footer-hint">
                        <kbd className="kbd">Esc</kbd>
                        <span className="footer-hint-text">close</span>
                      </span>
                    </div>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      )}
      {toast && (
        <div className="toast" style={{ whiteSpace: "pre-line", textAlign: "left", maxWidth: "90vw" }}>{toast}</div>
      )}
    </div>
  );
}

function iconClassFor(item: SearchItem | WebSuggestion): string {
  const type = item.type;
  if (type === "app") {
    return "result-icon--app";
  }
  switch (type) {
    case "history": return "web-history-icon";
    case "bookmark": return "web-bookmark-icon";
    case "url": return "web-url-icon";
    case "file": return "item-file-icon";
    case "folder": return "item-folder-icon";
    case "action": return "item-action-icon";
    case "settings": return "item-settings-icon";
    case "workspace": return "item-workspace-icon";
    case "ai": return "item-ai-icon";
    default: return "web-search-icon";
  }
}

function badgeClassFor(type: string): string {
  switch (type) {
    case "history": return "result-kind--visited";
    case "bookmark": return "result-kind--bookmark";
    case "app": return "result-kind--app";
    case "url": return "result-kind--url";
    case "file": return "result-kind--file";
    case "folder": return "result-kind--folder";
    case "action": return "result-kind--action";
    case "settings": return "result-kind--settings";
    case "workspace": return "result-kind--workspace";
    case "ai": return "result-kind--ai";
    default: return "result-kind--google";
  }
}

function badgeLabelFor(type: string, currentMode: InteractionMode): string {
  switch (type) {
    case "history": return "visited";
    case "bookmark": return "bookmark";
    case "app": return "app";
    case "url": return "open";
    case "file": return "file";
    case "folder": return "folder";
    case "action": return "command";
    case "settings": return "system";
    case "workspace": return "project";
    case "ai": return "ai";
    default: return currentMode === "web" ? "google" : "search";
  }
}

function ResultAppIcon({ item }: { item: SearchItem | WebSuggestion }) {
  const [imgError, setImgError] = useState(false);
  const iconSrc = item.icon && item.icon.startsWith("data:image/")
    ? item.icon
    : (item.path || item.target)
      ? `http://127.0.0.1:8000/omega/icon?path=${encodeURIComponent(item.path || item.target || "")}`
      : null;

  if (!iconSrc || imgError) {
    return <IconAppWindow size={18} stroke={1.8} className="tabler-result-icon tabler-icon--app" />;
  }

  return (
    <img
      src={iconSrc}
      alt=""
      className="result-app-icon"
      loading="lazy"
      onError={() => setImgError(true)}
    />
  );
}

function renderItemIcon(item: SearchItem | WebSuggestion) {
  const type = item.type;

  // 1. Applications: render real extracted Windows icon if available
  if (type === "app") {
    return <ResultAppIcon item={item} />;
  }

  // 2. Files: discriminate by file extension for accurate Tabler file types
  if (type === "file") {
    const rawTarget = (item.path || item.target || ("file_name" in item && item.file_name) || item.title || "").toLowerCase();
    if (rawTarget.endsWith(".pdf")) {
      return <IconFileTypePdf size={18} stroke={1.8} className="tabler-result-icon tabler-icon--pdf" />;
    }
    if (rawTarget.endsWith(".doc") || rawTarget.endsWith(".docx") || rawTarget.endsWith(".rtf") || rawTarget.endsWith(".odt")) {
      return <IconFileTypeDoc size={18} stroke={1.8} className="tabler-result-icon tabler-icon--doc" />;
    }
    if (rawTarget.endsWith(".xls") || rawTarget.endsWith(".xlsx") || rawTarget.endsWith(".csv") || rawTarget.endsWith(".tsv")) {
      return <IconFileTypeXls size={18} stroke={1.8} className="tabler-result-icon tabler-icon--xls" />;
    }
    if (rawTarget.endsWith(".ppt") || rawTarget.endsWith(".pptx")) {
      return <IconFileTypePpt size={18} stroke={1.8} className="tabler-result-icon tabler-icon--ppt" />;
    }
    if (
      rawTarget.endsWith(".txt") ||
      rawTarget.endsWith(".md") ||
      rawTarget.endsWith(".markdown") ||
      rawTarget.endsWith(".json") ||
      rawTarget.endsWith(".py") ||
      rawTarget.endsWith(".ts") ||
      rawTarget.endsWith(".js") ||
      rawTarget.endsWith(".rs") ||
      rawTarget.endsWith(".log")
    ) {
      return <IconFileText size={18} stroke={1.8} className="tabler-result-icon tabler-icon--text" />;
    }
    return <IconFile size={18} stroke={1.8} className="tabler-result-icon" />;
  }

  // 3. Folders
  if (type === "folder") {
    return <IconFolder size={18} stroke={1.8} className="tabler-result-icon tabler-icon--folder" />;
  }

  // 4. System Settings
  if (type === "settings") {
    return <IconSettings size={18} stroke={1.8} className="tabler-result-icon tabler-icon--settings" />;
  }

  // 5. Actions / Commands
  if (type === "action") {
    return <IconBolt size={18} stroke={1.8} className="tabler-result-icon tabler-icon--action" />;
  }

  // 6. Workspaces
  if (type === "workspace") {
    return <IconLayoutDashboard size={18} stroke={1.8} className="tabler-result-icon tabler-icon--workspace" />;
  }

  // 7. Search History
  if (type === "history") {
    return <IconClock size={18} stroke={1.8} className="tabler-result-icon tabler-icon--history" />;
  }

  // 8. Bookmarks
  if (type === "bookmark") {
    return <IconBookmark size={18} stroke={1.8} className="tabler-result-icon tabler-icon--bookmark" />;
  }

  // 9. URLs / Domains / Web Search
  if (type === "url" || ("domain" in item && Boolean(item.domain))) {
    return <IconWorld size={18} stroke={1.8} className="tabler-result-icon tabler-icon--url" />;
  }

  // 10. AI Actions
  if (type === "ai") {
    return <IconSparkles size={18} stroke={1.8} className="tabler-result-icon tabler-icon--ai" />;
  }

  // Default fallback for search suggestions
  return <IconSearch size={18} stroke={1.8} className="tabler-result-icon" />;
}

function renderHighlightedSuggestion(suggestion?: string, query?: string) {
  if (!suggestion) return null;
  const q = (query || "").trim().toLowerCase();
  const lower = suggestion.toLowerCase();
  const idx = q ? lower.indexOf(q) : -1;
  if (!q || idx === -1) {
    return <span>{suggestion}</span>;
  }
  const before = suggestion.slice(0, idx);
  const match = suggestion.slice(idx, idx + q.length);
  const after = suggestion.slice(idx + q.length);
  return (
    <span>
      {before && <span className="match-remainder">{before}</span>}
      <span className="match-highlight">{match}</span>
      {after && <span className="match-remainder">{after}</span>}
    </span>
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
    case "history": return "◷";
    default: return "•";
  }
}

createRoot(document.getElementById("root")!).render(<App />);
