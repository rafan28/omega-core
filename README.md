# Omega Core

[![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.dev/)
[![Tauri](https://img.shields.io/badge/Shell-Tauri%202-FFC131.svg)](https://tauri.app/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **"Tell me what you want your computer to do."**

Omega is a privacy-first, local AI operating layer for Windows. It understands
your computer context — apps, files, projects, activity history — and lets you
search, automate, and control your machine through one minimal, liquid-glass
command palette. Everything runs on your machine: SQLite, FAISS, and a local
Ollama model. No cloud, no telemetry.

---

## Highlights

- 🔍 **Unified launcher** — apps, files, folders, settings, workspaces with
  fuzzy + alias + acronym matching, real `.lnk` resolution, and
  frequency/recency ranking that learns what you use.
- 🧠 **Local RAG memory** — activity is embedded with `all-MiniLM-L6-v2` and
  indexed in FAISS; daily/weekly summaries answer "what was I working on?"
- ⚡ **Action planner** — natural language becomes a validated, typed plan
  (`Plan → Validate → Risk → Permission → Execute → Verify`). The LLM can
  only emit plans whose tools exist in a strict whitelist; it never touches
  a shell.
- 🛡️ **Permission tiers** — safe actions run automatically, disruptive ones
  ask in the overlay, hazard classes (delete / shell / registry / kill) are
  *unrepresentable* in the plan schema.
- ✅ **Verification + undo** — every action is verified by re-reading system
  state; reversible actions (rename/move/copy/volume) can be undone from
  action history.
- 🪟 **Liquid-glass shell** — Tauri 2 + React + TypeScript spotlight with
  Alt+Space, tray, one-palette-three-states UX (capsule → results →
  AI/plan), real backdrop blur, and 3.3 kB of gzipped UI.

## Architecture

```
            Alt+Space ──▶  ┌──────────────────────────┐
                           │   TAURI SHELL (Rust)     │  window · hotkey · tray
                           │   React + TS webview     │  capsule → panel → AI
                           └────────────┬─────────────┘
                                 HTTP / SSE (localhost:8000)
                                        ▼
                           ┌──────────────────────────┐
                           │   FASTAPI API LAYER      │  auth · rate limit · logs
                           └────────────┬─────────────┘
                     ┌──────────────────┼──────────────────┐
                     ▼                  ▼                  ▼
               /omega/search      /omega/router       /omega/execute
                     │                  │                  │
                     ▼                  ▼                  ▼
              SearchService        Query Router       Action Planner
              (apps·files·lnk)   (search|action|     (validate · risk ·
                     │            ai|memory)          permission)
                     │                                     │
                     │                                     ▼
                     │                             Computer Control
                     │                             apps · windows · files
                     │                             system · keyboard
                     │                                     │
                     └──────────────┬──────────────────────┘
                                    ▼
                     ┌────────────────────────────────┐
                     │   LOCAL KNOWLEDGE              │
                     │   SQLite + FAISS + MiniLM      │
                     │   activity · projects ·        │
                     │   summaries · workspaces ·     │
                     │   action history + undo        │
                     └────────────────┬───────────────┘
                                      ▼
                                  Ollama (local LLM)
```

## Quick Start

### Prerequisites
- **Python 3.11+**, **Node 18+**, **Rust** (for the shell)
- **[Ollama](https://ollama.com/)** running locally: `ollama pull llama3.2`

### 1. Backend
```powershell
python -m venv venv; .\venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        # set JARVIS_API_KEY
uvicorn api.main:app --host 127.0.0.1 --port 8000
```

### 2. Desktop shell
```powershell
npm install
npm run tauri dev             # development, with hot reload
npm run tauri build           # NSIS installer
```

Press **Alt+Space** anywhere to summon Omega.

### 3. Legacy HUD (optional)
`python run_overlay.py` still runs the previous PyQt6 overlay; it is
scheduled for removal now that the Tauri shell reaches parity.

## Omega API

The unified interface used by the shell:

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/omega/search?q=&cat=` | Ranked desktop search (apps, files, commands, workspaces) |
| `POST` | `/omega/router` | Classify query mode: `search` / `action` / `ai` / `memory` |
| `POST` | `/omega/plan` | Build + validate a plan without executing |
| `POST` | `/omega/execute` | Run the plan pipeline (L2 plans require `confirmed: true`) |
| `POST` | `/omega/launch` | Execute a launcher item from search results |
| `GET` | `/omega/history` | Recent action history with verification results |
| `POST` | `/omega/history/{id}/undo` | Undo a reversible action |

Plus all 20+ existing endpoints (`/chat`, `/chat/stream`, `/memory/*`,
`/context`, `/workspaces/*`, `/actions/*`, `/privacy/*`, `/retention/*`).
Authentication: `X-API-Key` header.

## Permission Tiers

| Tier | Behavior | Examples |
|------|----------|----------|
| **L1 — Safe** | Auto-execute | open app/file/URL, focus window, settings pages, search, screenshots |
| **L2 — Confirm** | Ask in overlay | close app, create/rename/move/copy, set volume, type text |
| **L3 — Forbidden** | Not representable | delete files, shell commands, registry, killing untracked apps |

## Configuration

Key options in `config.json` (env overrides with `JARVIS_` prefix):

| Key | Default | Description |
|-----|---------|-------------|
| `model` | `llama3.2` | Ollama model |
| `llm_timeout_seconds` | `10` | Hard timeout for planner LLM calls |
| `api_key` | — | REST API key (`X-API-Key`) |
| `tracker_poll_interval` | `30` | Activity poll seconds |
| `memory_retention_days` | `30` | Retention window |

## Testing

```powershell
pytest -q                     # 202 tests
npm run build                 # shell typecheck + bundle
cargo check --manifest-path src-tauri/Cargo.toml
```

## Roadmap

- [x] Phase 1 — Foundation (memory, activity, RAG, API)
- [x] Phase 2 — Launcher (desktop search service, ranking)
- [x] Phase 3 — Desktop shell (Tauri 2 + React, liquid glass)
- [x] Phase 4 — Action engine (planner, permissions, verification, undo)
- [ ] Phase 5 — Windows UI Automation (in-app control)
- [ ] Phase 6 — Browser intelligence (tabs, history, reopen)
- [ ] Phase 7 — Intelligent agent (scenario orchestration)

## License

MIT License © 2026 Omega Core Authors.
