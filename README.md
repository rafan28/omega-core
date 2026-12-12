# Omega

**Your desktop. Your workflow. One launcher.**

[![OS](https://img.shields.io/badge/OS-Windows%2010%20%7C%2011%20(x64)-0078D4.svg)](https://www.microsoft.com/windows)
[![Release](https://img.shields.io/badge/Version-2.0.0--rc%20(Pre--Release)-orange.svg)](https://github.com/rafan28/omega-core/releases)
[![Shell](https://img.shields.io/badge/Shell-Tauri%202%20%2B%20React-FFC131.svg)](https://tauri.app/)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite-009688.svg)](https://fastapi.dev/)
[![Local AI](https://img.shields.io/badge/Local%20AI-Ollama-black.svg)](https://ollama.com/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

## Introduction

Omega is a local-first Windows desktop assistant that brings application and file search, Google web search, workspace capture and restoration, Chromium browser tab recovery, and Ollama-assisted document analysis into one transparent floating overlay.

The packaged Windows installer bundles the Tauri desktop shell, local FastAPI backend (`omega-backend.exe`), and `all-MiniLM-L6-v2` embeddings so everyday launcher, search, and workspace workflows work without installing Python or Node.js. Document analysis and AI chat connect to an optional local Ollama instance on your machine.

> [!NOTE]
> **Release Status:** Omega `v2.0.0` is a **pre-public release candidate / early beta** for **Windows 10 & 11 (x64)**. Repository links and release URLs are prepared ahead of public visibility.

---

## Screenshots

### Main Floating Search Pill
Idle transparent search pill summoned over the desktop with `Ctrl + Space`.

<img src="assets/screenshots/01-floating-search-pill.webp.png" alt="Omega idle floating search pill" width="760" />

### Universal Search Dropdown
Search installed applications (with extracted native Windows icons), local files, and direct **Analyze** actions.

<img src="assets/screenshots/02-universal-search-dropdown.webp.png" alt="Omega Universal Search dropdown showing Brave icons and file results" width="760" />

### Google Search Mode
Switch with `Ctrl + Shift + Space` to search Google or jump directly to visited sites with inline completion.

<img src="assets/screenshots/03-google-search-mode.webp.png" alt="Omega Google Search mode with green highlight and inline completion" width="760" />

### Workspace Search Results
Quickly find and restore saved workspaces or open the workspace manager directly from search.

<img src="assets/screenshots/04-workspace-search-results.webp.png" alt="Omega Workspace search results for Coding, Gaming, and Study" width="760" />

### Workspace Management Panel
Capture desktop snapshots, review restorable vs. missing apps, create profiles, or trigger **Restore**, **Edit**, **Duplicate**, and **Delete**.

<img src="assets/screenshots/05-workspace-management.webp.png" alt="Omega Workspace Management panel showing saved workspace cards" width="760" />

### Document Analysis Panel
Stream structured summaries, key findings, concept explanations, and contextual follow-up Q&A powered by local Ollama.

<img src="assets/screenshots/06-document-analysis.webp.png" alt="Omega Document Analysis view summarizing a presentation file" width="760" />

#### Remaining Screenshots Still Needed
- **Workspace Editor:** Add a capture showing workspace editing (app launch arguments, working directories, and window arrangement).
- **Browser Tab Restoration:** Add a capture showing saved tabs restored in Microsoft Edge or Google Chrome.

---

## Features

### Universal Search
- **Application Discovery & Real Icons:** Indexes Start Menu shortcuts, UWP apps, and built-in Windows tools using fuzzy, prefix, and acronym matching (`rapidfuzz`), rendering cached native `.exe`, `.lnk`, and UWP icons alongside Tabler outline icons.
- **Files, Folders & System Commands:** Searches recent files, Desktop, Documents, and Downloads, plus Windows Settings deep links (`ms-settings:*`), workspace actions, and startup preferences ranked by local frequency and recency.

### Web Search
- **Dedicated Google Search Mode:** Opens with a green outline and switches suggestions toward web lookups.
- **Unified Autocomplete & Direct URLs:** Combines local `Default` profile history/bookmarks from Chrome, Edge, and Brave with Google query suggestions and recent Omega searches, or opens typed domains and full URLs directly in your default browser.

### Workspace Management
- **Desktop Capture & Restoration:** Snapshots running apps, launch arguments, working directories, window coordinates (`X`, `Y`, width, height), monitor assignments, window states (`normal`, `maximized`, `minimized`), and open browser tabs.
- **Full Profile Editing:** Add, remove, replace, or reorder applications, edit launch settings and window geometry, duplicate profiles, and delete workspaces behind native confirmation dialogs without accidentally launching apps on save.
- **Duplicate-Safe Launches:** Focuses matching already-open windows instead of spawning redundant copies.

### AI-Powered Document Analysis
- **Unified Analyze Workflow:** Select **Analyze** from a file result (or choose a document inside AI mode) to generate an overview, clear explanations of key concepts, and main conclusions.
- **Supported Formats:** `.pdf`, `.docx`, `.pptx`, `.txt`, `.md`/`.markdown`, and source/structured files (`.py`, `.js`, `.ts`, `.tsx`, `.json`, `.csv`, `.html`, `.xml`, `.yaml`, `.rs`, `.cpp`, `.c`, `.java`, `.go`, `.sql`, `.bat`, `.ps1`, and related text formats).
- **Contextual Follow-Ups & Chunking:** Ask custom follow-up questions or use quick prompts (*Make this simpler*, *Explain in more detail*, *Give practical examples*, *What are the main conclusions?*). Documents over 12,000 characters use chunked semantic retrieval (`all-MiniLM-L6-v2` + FAISS).
- **Explicit Extraction Errors:** Password-protected PDFs and image-only scanned PDFs with no extractable text report a clear error rather than empty output.

### Local AI Mode
- **Streaming Chat:** Double-tap `Space` on an empty search bar to ask local Ollama questions, optionally enriched with local SQLite activity context and FAISS retrieval.
- **Voice Input:** Includes a microphone toggle using browser audio/Web Speech APIs where supported by WebView2.

### Native Desktop Experience
- **Transparent Floating Overlay:** Built on Tauri 2 without window borders or opaque container backgrounds, anchored near the top-center of the monitor currently holding the cursor.
- **Single-Instance Guard & Tray Controls:** Enforces one session per user via a Win32 named mutex and wake event; re-launching `omega.exe` activates the running overlay.
- **Automatic Windows Startup:** Registered per-user (`HKCU`) by default on installed builds, with instant tray and search-bar toggles.

---

## Installation (Windows)

Omega ships as a standalone Windows desktop installer. Everyday users do **not** need Python, Node.js, Rust, or any terminal setup.

### System Requirements
- **Operating System:** Windows 10 or Windows 11 (64-bit / x64).
- **Bundled Runtime:** The installer includes the Tauri desktop shell, packaged local backend (`omega-backend.exe`), and the `all-MiniLM-L6-v2` embedding model.
- **Microsoft Edge WebView2 Runtime:** Pre-installed on Windows 11 and most updated Windows 10 systems. If missing, the installer automatically downloads WebView2's lightweight bootstrapper during setup.
- **Ollama (Optional):** Required **only** for document analysis (`Analyze`) and local AI chat. Universal Search, Google Search, Workspaces, and browser tab restoration all work without Ollama.

### Download and Installation
> **Availability Note:** A public GitHub Release is not live yet while the repository prepares for public beta. Once published, the installer will be available on the [GitHub Releases](https://github.com/rafan28/omega-core/releases) page.

1. Download **`Omega_2.0.0_x64-setup.exe`** from the GitHub Releases page once published.
2. Double-click **`Omega_2.0.0_x64-setup.exe`** to start the Windows NSIS setup wizard. *(If Windows SmartScreen displays an "Unknown publisher" prompt for an unsigned pre-release binary, click **More info** → **Run anyway** only if downloaded from the official repository Releases page.)*
3. Follow the prompts to install. Omega installs per-user into **`%LOCALAPPDATA%\Omega`** and does **not** require Administrator privileges.
4. If Edge WebView2 Runtime is missing on your PC, allow the installer to fetch and install the WebView2 bootstrapper when prompted.
5. After setup finishes, launch **Omega** from the Start Menu or Desktop shortcut.

### First-Time Setup
1. **Verify Omega is running:** On launch, Omega automatically starts its local backend (`omega-backend.exe`), shows an icon in the Windows system tray, and displays the floating search pill.
2. **Open Universal Search:** Press **`Ctrl + Space`** anywhere (or left-click the tray icon) to search installed apps, files, settings, and workspaces.
3. **Open Google Search:** Press **`Ctrl + Shift + Space`** to switch the pill to Google Search mode (green outline).
4. **Automatic Windows Startup:** Installed builds register `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\Omega` by default so Omega starts automatically when you sign in to Windows. Right-click the **Omega** tray icon (or search `startup` inside Omega and press `Enter`) to toggle **Start Omega when I sign in to Windows** anytime.
5. **Set up Ollama (Optional):** To enable **Analyze** and local AI chat, follow [Local AI Setup (Ollama)](#local-ai-setup-ollama) to install Ollama and pull `llama3.2`.
6. **Need help?** If Omega does not open, shortcuts conflict, or Ollama isn't detected, see [Troubleshooting](#troubleshooting).

---

## Getting Started

1. **Open Omega:** Press `Ctrl + Space` (or click the **Omega** tray icon).
2. **Launch Apps or Open Files:** Type an app name (`vscode`, `edge`), setting (`sound settings`), or document filename, use `ArrowUp`/`ArrowDown` to select, and press `Enter`.
3. **Search Google:** Press `Ctrl + Shift + Space`, type a query or URL (`github.com`), press `Tab` to accept inline completions, and press `Enter` to open in your default browser.
4. **Analyze a Document:** Search for a supported document file, click **Analyze**, and ask follow-up questions at the bottom of the analysis card.
5. **Save and Restore Workspaces:**
   - Type `capture desktop` or `save workspace as coding` to snapshot open apps and browser tabs.
   - Type `list workspaces` to view, edit, duplicate, restore, or delete profiles.
   - Type `restore coding` (or `coding workspace`) to restore saved windows and browser tabs.

---

## Keyboard Shortcuts

Verified against [the native shell](src-tauri/src/main.rs), [hotkey state machine](src-tauri/src/state_machine.rs), [search overlay](src/main.tsx), and [AI/document view](src/components/MorphOrb.tsx).

| Shortcut / Input | Scope | Action | Notes |
|---|---|---|---|
| `Ctrl + Space` | Global | Open Universal Search / toggle closed | Automatic fallback: `Ctrl + Alt + Space` |
| `Ctrl + Shift + Space` | Global | Open or switch to Google Search / toggle closed | Automatic fallback: `Ctrl + Shift + Alt + Space` |
| `Space` × 2 | Empty search pill | Switch to Local AI / Document mode | Empty query, 40–400 ms between presses |
| `ArrowDown` / `ArrowUp` | Search results | Navigate results list | Restores typed query at index `-1` |
| `Tab` | Search pill | Accept inline completion or highlighted text | Works in Web Search and Universal Search |
| `Enter` | Search / AI | Launch item, run command, search, or submit prompt | Sends follow-ups inside Document Analysis |
| `Escape` | Overlay | Stop voice input → close Workspace panel → hide overlay | In AI mode: clears text or returns to Universal Search |
| `Backspace` | Empty AI input | Return from AI mode to Universal Search | Triggers only when input is empty |

Hotkeys are stored in `%APPDATA%\Omega\config.json` (see [Configuration Reference](docs/configuration.md)).

---

## Local AI Setup (Ollama)

Omega sends document analysis and AI chat prompts to [Ollama](https://ollama.com/) at `http://127.0.0.1:11434`.

1. **Install Ollama:** Download from [ollama.com/download/windows](https://ollama.com/download/windows).
2. **Download the default model (`llama3.2`):**
   ```powershell
   ollama pull llama3.2
   ```
3. **Confirm Ollama is active:**
   ```powershell
   ollama list
   ```
   *(If the service is stopped, open Ollama from the Start Menu or run `ollama serve`.)*
4. **Automatic Detection:** Omega checks `http://127.0.0.1:11434/api/tags` and displays targeted setup instructions if Ollama is not installed, not running, or missing the configured model (`llama3.2` by default; configurable via `"model"` in `config.json` or `JARVIS_MODEL`).

---

## Workspaces and Browser Restoration

### Example Workflow
Open **Visual Studio Code**, **Windows Terminal**, and **Microsoft Edge** with multiple open tabs, press `Ctrl + Space`, and run `save workspace as coding`. Omega stores each app's launch target, window position/size/state, and open Edge tab URLs. After closing those applications, running `restore coding` (or clicking **Restore** in `list workspaces`) relaunches your workspace apps at their saved coordinates and reopens Edge via `--new-window <urls...>` in the saved tab order.

### Browser Coverage, Profiles & Limitations
- **Supported Browsers for Tab Recovery:** **Microsoft Edge** (`msedge.exe`), **Google Chrome** (`chrome.exe`), and **Brave** (`brave.exe`) on Windows.
- **How Sessions Are Restored:** Tab URLs are resolved through Windows UI Automation paired with local Chromium profile metadata (History SQLite, SNSS session/tab files, and Bookmarks). Omega **never copies browser cookies, passwords, or auth databases**; restored tabs open inside your normal local browser profile and rely on its existing sign-in state.
- **Limitations:** `InPrivate` / `Incognito` tabs and internal URLs (`edge://`, `chrome://`, `brave://`, `about:`, `javascript:`, `data:`) are excluded. Existing browser windows matching the saved tab set are focused rather than duplicated. Non-Chromium browsers (such as Firefox) can be launched as applications without per-tab URL restoration, and elevated administrator windows may restrict win32 repositioning.

---

## Privacy and Data Handling

Omega keeps desktop search, workspace management, and AI document processing local to your Windows account while making explicit external network calls only for Web Search autocomplete, browser navigation, and first-time WebView2 installation checks.

### Local Storage & Processing
In packaged builds, writable state lives under `%APPDATA%\Omega\` (or the repository root in unconfigured local runs):
- **SQLite Database (`%APPDATA%\Omega\jarvis_memory.db`):** Stores saved workspaces, captured window/tab URLs, optional foreground activity tracking (`activity_log`), project context, daily/weekly summaries, and launcher usage history.
- **Settings & Privacy Rules (`%APPDATA%\Omega\config.json`, `privacy.json`):** Stores hotkeys, Ollama model, startup flag, tracked app exclusions (defaults: `1Password`, `KeePass`, `Bitwarden`), and title redaction keywords (defaults: `password`, `private`, `incognito`).
- **Vectors, Logs & Icon Cache (`%APPDATA%\Omega\embeddings\`, `logs\`):** Stores local FAISS indexes built with the bundled `all-MiniLM-L6-v2` model, extracted app PNG icons, and logs. Chromium `History` reads use temporary SQLite copies deleted immediately after querying.
- **Local AI Inference:** Document text and AI prompts are transmitted only to `http://127.0.0.1:11434`.

### External Network Communication
- **Google Autocomplete:** Entering 2+ characters in Web Search mode (`Ctrl + Shift + Space`) sends query suggestions requests to `https://suggestqueries.google.com/complete/search`.
- **Website Navigation:** Submitting a search or selecting a URL opens the destination in your default web browser.
- **Installer Prerequisite Check:** If Microsoft Edge WebView2 Runtime is absent during setup, the NSIS installer uses Tauri's `downloadBootstrapper` to retrieve it from Microsoft.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Desktop Shell** | [Tauri 2](https://tauri.app/) (Rust), `winreg`, `tauri-plugin-global-shortcut`, `tauri-plugin-shell`, `tauri-plugin-dialog`, Win32 APIs |
| **Frontend UI** | [React 18](https://react.dev/), [TypeScript 5](https://www.typescriptlang.org/), [Vite 6](https://vite.dev/), [`@tabler/icons-react`](https://tabler.io/icons), HTML5 Canvas |
| **Backend API** | Python 3.11–3.13, [FastAPI](https://fastapi.dev/), [Uvicorn](https://www.uvicorn.org/), [Pydantic v2](https://docs.pydantic.dev/), [APScheduler](https://apscheduler.readthedocs.io/) |
| **Search & Storage** | SQLite, [FAISS](https://github.com/facebookresearch/faiss) (`faiss-cpu`), [SentenceTransformers](https://www.sbert.net/) (`all-MiniLM-L6-v2`), PyTorch, `rapidfuzz`, `httpx` |
| **Documents & Local AI** | [Ollama](https://ollama.com/), `pypdf`, `python-docx`, ZIP/XML `.pptx` parser |
| **Windows & Packaging** | `pywin32`, `comtypes`, `psutil`, Pillow, [PyInstaller](https://pyinstaller.org/) (`omega-backend.exe`), NSIS |

---

## Troubleshooting

<details>
<summary><strong>Omega is not opening or the floating overlay is missing</strong></summary>

- Check the Windows system tray (near the clock) and press `Ctrl + Space`. Launching `omega.exe` again wakes the active single instance instead of opening a second window.
- Ensure Microsoft Edge WebView2 Runtime is installed and verify antivirus software has not blocked `%LOCALAPPDATA%\Omega\resources\backend\omega-backend.exe`.

</details>

<details>
<summary><strong>Global keyboard shortcuts are not responding</strong></summary>

- Another application (such as PowerToys or an IDE) may already claim `Ctrl + Space`. Try the automatic fallback **`Ctrl + Alt + Space`** (and **`Ctrl + Shift + Alt + Space`** for Google Search), or customize shortcuts in `%APPDATA%\Omega\config.json` and restart Omega.

</details>

<details>
<summary><strong>Ollama is not detected</strong></summary>

- Confirm Ollama is installed from [ollama.com/download/windows](https://ollama.com/download/windows) and running in the Windows system tray (or start it manually with `ollama serve`).
- Verify `http://127.0.0.1:11434/api/tags` responds or run `ollama list` in a terminal.

</details>

<details>
<summary><strong>Configured Ollama model is unavailable</strong></summary>

- Pull the default model (`ollama pull llama3.2`) or check which model name is configured under `"model"` in `%APPDATA%\Omega\config.json`.
- For PDFs, password-protected or image-only scanned documents without extractable text require external OCR before analysis.

</details>

<details>
<summary><strong>Search returns no results or misses a newly installed app</strong></summary>

- Start Menu and UWP app indexing runs asynchronously for 2–3 seconds after cold launch; wait briefly and retry typing.
- Check `http://127.0.0.1:8000/health` or review logs in `%APPDATA%\Omega\logs\`.

</details>

<details>
<summary><strong>Applications, workspaces, or browser tabs fail to restore</strong></summary>

- Verify saved executable/shortcut paths still exist via **Edit** inside `list workspaces`.
- Elevated administrator windows may prevent standard-user Omega processes from launching or repositioning them.
- Browser tab restoration applies to normal windows in **Microsoft Edge**, **Google Chrome**, and **Brave** (`InPrivate`/`Incognito` and internal browser URLs are skipped).

</details>

<details>
<summary><strong>Automatic Windows startup does not work</strong></summary>

- Verify **Start Omega when I sign in to Windows** is checked in the tray menu, enabled in Windows Task Manager → **Startup apps**, and present under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\Omega`.

</details>

---

## Contributing and Local Development

Technical details live separately under `docs/`:
- [Architecture Overview](docs/architecture.md) *(legacy v1 design notes in [`notes/architecture.md`](notes/architecture.md))*
- [API Reference](docs/api-reference.md)
- [Configuration Reference](docs/configuration.md)

### 1. Prerequisites
- **Windows 10 / 11 (x64)**
- **Python 3.11–3.13**
- **Node.js 18+** & **npm**
- **Rust toolchain** (`rustup` / `cargo`) + **Visual Studio C++ Build Tools**
- **Ollama** (optional unless developing AI / document analysis features)

### 2. Clone Repository
```powershell
git clone https://github.com/rafan28/omega-core.git
cd omega-core
```

### 3. Create and Activate Python Virtual Environment
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 4. Install Backend Dependencies
```powershell
pip install -r requirements-api.txt
pip install pywin32 comtypes pypdf python-docx rapidfuzz httpx Pillow pyinstaller pytest
```
*(Or install the frozen environment snapshot via `pip install -r requirements.txt`.)*

### 5. Install Frontend Dependencies
```powershell
npm install
```

### 6. Configure Environment Variables
Optionally copy `.env.example` to `.env` to override defaults with `JARVIS_*` environment variables:
```powershell
copy .env.example .env
```

### 7. Start Backend
```powershell
.\venv\Scripts\python.exe run_api.py
```

### 8. Start Tauri Development Application
In a second terminal:
```powershell
npm run tauri dev
```
*(Development builds in `target\` automatically skip writing `HKCU\...\Run\Omega` startup entries.)*

### 9. Run Tests
```powershell
.\venv\Scripts\python.exe -m pytest tests -q
npm run build
cargo test --manifest-path src-tauri\Cargo.toml
```

### 10. Build Standalone Windows Installer
```powershell
.\venv\Scripts\python.exe build_backend.py
npx tauri build --bundles nsis
```
Produces `src-tauri\target\release\bundle\nsis\Omega_2.0.0_x64-setup.exe`.

Pull requests should branch cleanly from `main`, keep edits scoped, include or update relevant tests under `tests/`, and verify `npm run build` and `cargo test` pass.

---

## Known Limitations

- **Windows-only desktop target:** Global shell integration, UI Automation tab capture, Win32 window management, `.lnk` icon extraction, and sign-in startup require **Windows 10/11 (x64)**.
- **Pre-public Release Candidate (`v2.0.0`):** Certain Store/UWP app icons, elevated windows, and multi-domain tabs with identical truncated UI titles may require manual edits.
- **Chromium `Default` profile autocomplete:** Local browser history indexing in Web Search checks each supported browser's `Default` profile path, whereas workspace tab URL resolution inspects profile directories during UI Automation capture.
- **No built-in OCR:** Image-only or encrypted PDFs return an extraction error instead of performing OCR.
- **Legacy repository files:** Older Phase 1–4 files (`run_overlay.py` PyQt6 HUD and `frontend/` static mount at `/app`) remain in the repository alongside the primary Tauri 2 + React desktop shell.

---

## License

This project is licensed under the **MIT License** — see [LICENSE](LICENSE) for full terms.
