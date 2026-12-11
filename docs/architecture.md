# Omega Architecture

Omega (`v2.0.0`) pairs a lightweight **Tauri 2 (Rust + React/TypeScript)** floating desktop shell with a packaged **FastAPI** backend (`omega-backend.exe`) communicating over `http://127.0.0.1:8000` (with `X-API-Key` header authentication).

---

## System Diagram

```
Global Hotkeys (Ctrl+Space / Ctrl+Shift+Space) & System Tray
                     │
                     ▼
┌─────────────────────────────────────────────────────────────┐
│                Tauri 2 Desktop Shell (Rust)                 │
│  • Frameless transparent WebView2 overlay                   │
│  • Single-instance Win32 mutex & wake event                 │
│  • Active-monitor placement & dynamic height sizing         │
│  • HKCU Run auto-start management & native dialog control   │
└──────────────────────────┬──────────────────────────────────┘
                           │ IPC (`invoke` / `mode-changed`)
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                   React + TypeScript UI                     │
│  • Search pill + HandoffBeam canvas outline                 │
│  • Universal Search / Google Search / Workspace / Analyze   │
│  • SSE consumer & visibility-aware health checks            │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP / SSE (`127.0.0.1:8000`)
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                   FastAPI Backend Layer                     │
│  • API key auth, IP rate limiting, request logging          │
│  • /omega/*  /omega/document/*  /workspaces/*               │
│  • /chat/*   /memory/*  /context/*  /actions/*  /privacy/*  │
└───┬──────────────────┬──────────────────┬───────────────────┘
    │                  │                  │
    ▼                  ▼                  ▼
Search & Icons     Workspaces &       AI, RAG & Documents
• SearchService    • WorkspaceManager • DocumentExtractor
• .lnk/.exe icons  • Win32 placement  • DocumentAnalyst
• Browser history  • Chromium UIA +   • ActionPlanner (L1/L2/L3)
  & Google Suggest   SNSS/History tabs• ActivityTracker + Embedder
    │                  │                  │
    └──────────────────┴─────────┬────────┘
                                 ▼
        ┌────────────────────────────────────────────┐
        │          Local Persistence & Models        │
        │  • SQLite (`jarvis_memory.db`)             │
        │  • FAISS (`faiss.index`, `metadata.json`)  │
        │  • Bundled `all-MiniLM-L6-v2` embeddings   │
        │  • Local Ollama (`127.0.0.1:11434`)        │
        └────────────────────────────────────────────┘
```

---

## Subsystems Overview

- **Tauri Shell (`src-tauri/src/`):** Manages transparent floating window creation, global hotkeys (`hotkey.rs`, `state_machine.rs`), single-instance enforcement, Windows `HKCU` Run startup entries (`config.rs`, `main.rs`), and backend child process lifecycle (`ensure_backend_running` / Win32 Job Object).
- **Search & Icon Pipeline (`omega/search/`, `omega/computer/`):** Indexes Start Menu `.lnk` shortcuts, UWP apps, Desktop/Documents/Downloads, recent files, settings commands, and saved workspaces using `rapidfuzz` and usage weighting, while extracting and caching native Windows application icons.
- **Workspaces & Browser Tab Restoration (`jarvis/workspaces.py`, `omega/computer/browser_tabs.py`):** Snapshots desktop windows (executable, args, cwd, geometry, monitor, state) and extracts Chromium tabs (Microsoft Edge, Google Chrome, Brave) via Windows UI Automation paired with temporary read-only History SQLite, SNSS session, and Bookmark lookups.
- **Document Analysis (`omega/document/`):** Extracts text from PDF (`pypdf`), DOCX (`python-docx`), PPTX (ZIP/XML), and plain-text/code formats, streaming analyses and context-grounded follow-up answers from local Ollama. Documents over 12,000 characters use semantic chunk retrieval via `all-MiniLM-L6-v2` and FAISS.
- **Action Planner & Permission Tiers (`omega/ai/planner.py`, `omega/computer/executor.py`):** Validates LLM/fast-path tool plans against an explicit tool whitelist using strict risk tiers:

| Tier | Risk Level | Behavior | Example Tools |
|---|---|---|---|
| **L1** | `safe` | Auto-executes | `open_application`, `focus_application`, `open_path`, `reveal_path`, `search_files`, `open_settings`, `snap_window`, `move_window`, `take_screenshot`, `set_clipboard` |
| **L2** | `confirm` | Requires user confirmation | `close_application`, `close_window`, `create_folder`, `create_file`, `rename_path`, `move_path`, `copy_path`, `set_volume_level`, `set_muted`, `type_text`, `press_hotkey`, `paste_clipboard` |
| **L3** | `forbidden` | Unrepresentable in tool whitelist / blocked | `delete_file`, `delete_folder`, `run_shell`, `modify_registry` |

*(For historical Jarvis CLI/PyQt6 Phase 1–4 notes, see [`notes/architecture.md`](../notes/architecture.md).)*
