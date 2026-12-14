# Omega v2.0.0 — Pre-Public Release Candidate

**Installer:** `Omega_2.0.0_x64-setup.exe` (Windows 10 / 11, 64-bit, per-user NSIS installer)

---

## Overview

Omega is a local-first Windows desktop assistant bringing application & file search, Google web search, workspace capture & restoration, Chromium browser tab recovery, and Ollama-assisted document analysis into one transparent floating overlay.

This standalone Windows installer packages:
- The **Tauri 2 (Rust + React/TypeScript)** floating desktop shell (`omega.exe`)
- The **FastAPI backend** compiled via PyInstaller (`omega-backend.exe`)
- Bundled **`all-MiniLM-L6-v2`** semantic embedding model for offline vector search & large-document RAG

End users do **not** need Python, Node.js, or Rust installed.

---

## Installation

1. Download **`Omega_2.0.0_x64-setup.exe`** from the GitHub Releases assets below.
2. Double-click **`Omega_2.0.0_x64-setup.exe`** to run the installer.
   - Installs per-user under `%LOCALAPPDATA%\Omega` (no Administrator privileges required).
   - If Microsoft Edge WebView2 Runtime is missing, the installer automatically downloads its lightweight bootstrapper.
   - *(On unsigned early pre-release builds, if Windows SmartScreen prompts, choose **More info** → **Run anyway** only when downloaded from the official repository Releases page.)*
3. Launch **Omega** from the Windows Start Menu (`Omega`) or Desktop shortcut.
4. **Shortcuts & Startup:**
   - Press **`Ctrl + Space`** for Universal Search (`Ctrl + Alt + Space` fallback).
   - Press **`Ctrl + Shift + Space`** for Google Search mode (`Ctrl + Shift + Alt + Space` fallback).
   - Double-tap **`Space`** on an empty search bar for Local AI mode.
   - Sign-in startup (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run\Omega`) is enabled by default and can be toggled anytime from the system tray menu or by searching `startup`.
5. **Optional Local AI Setup (Ollama):** Install [Ollama](https://ollama.com/download/windows) and run `ollama pull llama3.2` to enable Document **Analyze** and Local AI chat. Universal Search, Web Search, Workspaces, and browser tab restoration work without Ollama.

---

## Concise Changelog (`v2.0.0`)

- **Desktop Shell & Floating Overlay:** Transparent, frameless Tauri 2 + React launcher overlay anchored near the top-center of the active monitor with `HandoffBeam` orange/green mode indicators, single-instance Win32 mutex/wake guard, and per-user Windows sign-in startup toggle.
- **Universal Search & Real App Icons:** Ranked Start Menu, UWP, recent file, folder, settings, and workspace search with native `.exe`/`.lnk`/UWP icon extraction and caching alongside Tabler outline icons.
- **Web Search Mode:** Dedicated Google Search mode combining local `Default` Chromium history/bookmarks (Chrome, Edge, Brave), recent Omega queries, Google autocomplete suggestions, and direct URL opening.
- **Workspaces & Browser Restoration:** Full workspace creation, live desktop capture, inline editing (metadata, apps, arguments, working directories, window coordinates/states), duplication, native delete confirmation, and Chromium tab URL restoration (Edge, Chrome, Brave).
- **Unified Document Analysis:** Single **Analyze** workflow across `.pdf`, `.docx`, `.pptx`, `.txt`, `.md`, and source files with local Ollama streaming, context-grounded follow-ups, FAISS chunk retrieval (>12,000 chars), and clear error states for scanned/encrypted PDFs or missing Ollama/models.
- **Performance & Footprint:** Lazy loading of `SentenceTransformer` embeddings, shared document/backend embedder instance, deduplicated startup scanning, idle `HandoffBeam` animation sleep, and visibility-aware health checks.

---

## Known Limitations

- **Windows-only desktop target:** UI Automation tab capture, Win32 window placement, `.lnk` icon extraction, and registry sign-in startup require Windows 10 or 11 (x64).
- **Pre-public Release Candidate (`v2.0.0`):** Certain Store/UWP app icons, elevated administrator windows, or tabs with identical truncated titles across domains may require manual workspace edits.
- **No built-in OCR:** Image-only scanned PDFs and encrypted PDFs without extractable text return an explicit error rather than running OCR.
- **Browser scope:** Tab capture/restoration applies to normal windows in Microsoft Edge, Google Chrome, and Brave (`InPrivate`/`Incognito` and internal browser URLs are excluded); Web Search history autocomplete reads each browser's `Default` profile.
- **Unsigned installer:** Not yet Authenticode-signed, so Windows SmartScreen may show a first-run warning.
