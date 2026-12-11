# Omega API Reference

The local FastAPI backend listens on `http://127.0.0.1:8000`. Protected routes require the `X-API-Key` header configured in `config.json` (or `JARVIS_API_KEY`). `/health`, `/docs`, `/redoc`, `/openapi.json`, and `/app` are exempt from auth middleware.

---

## Core Shell & Launcher (`/omega`)

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Service health, tracker status, SQLite count, embedder count, and Ollama readiness |
| `GET` | `/omega/ai/status` | Local Ollama installation, service status, and configured model check |
| `GET` | `/omega/search?q=&cat=` | Ranked desktop search across apps, files, folders, commands, settings, and workspaces |
| `GET` | `/omega/suggestions?q=&limit=` | Unified web autocomplete combining browser history/bookmarks and Google Suggest |
| `GET` | `/omega/icon?path=` | Extract and return PNG icon bytes for an `.exe`, `.lnk`, or shell target |
| `POST` | `/omega/router` | Deterministic query classifier (`search`, `action`, `ai`, `memory`) |
| `POST` | `/omega/plan` | Build and validate an `ActionPlan` without executing |
| `POST` | `/omega/execute` | Execute a validated plan (L2 plans require `confirmed: true`) |
| `POST` | `/omega/launch` | Record or trigger launcher item execution |
| `GET` | `/omega/history` | Recent executed action history |
| `POST` | `/omega/history/{entry_id}/undo` | Undo reversible actions (rename, move, copy, volume) |

---

## Document Analysis (`/omega/document` or `/document`)

| Method | Path | Description |
|---|---|---|
| `POST` | `/omega/document/stream` | SSE stream for document extraction, analysis, explanation, and follow-up Q&A |
| `GET` | `/omega/document/info` | Inspect metadata and extractability for a local file path |
| `POST` | `/omega/document/pick` | Open native Windows file picker dialog |
| `GET` | `/omega/document/recent` | List recently discovered local documents |

---

## Workspaces (`/workspaces`)

| Method | Path | Description |
|---|---|---|
| `GET` | `/workspaces/` | List saved workspaces |
| `GET` | `/workspaces/desktop-state` | Inspect current open windows and Chromium browser tabs without saving |
| `POST` | `/workspaces/` | Create a workspace manually (`201`) |
| `POST` | `/workspaces/capture` | Capture current desktop windows and browser tabs as a workspace (`201`) |
| `GET` | `/workspaces/{name}` | Fetch full configuration for a workspace |
| `PUT` | `/workspaces/{name}` | Update workspace metadata, apps, arguments, window bounds, or tabs |
| `POST` | `/workspaces/{name}/duplicate` | Duplicate an existing workspace (`201`) |
| `DELETE` | `/workspaces/{name}` | Delete a workspace |
| `POST` | `/workspaces/{name}/restore` | Restore applications, window layouts, and saved browser tabs |
| `POST` | `/workspaces/{name}/launch` | Launch workspace apps |
| `POST` | `/workspaces/{name}/snapshot` | Update an existing workspace from live desktop windows |

---

## Memory, Context, Chat & Privacy

| Group | Endpoints | Purpose |
|---|---|---|
| **Chat** | `POST /chat/`, `POST /chat/stream`, `GET /chat/history`, `DELETE /chat/history`, `GET /chat/status` | Streaming or synchronous Ollama chat with conversation history |
| **Memory** | `GET /memory/recent`, `GET /memory/today`, `GET /memory/date/{date_str}`, `GET /memory/stats`, `GET /memory/search`, `POST /memory/embed`, `POST /memory/summarize`, `GET /memory/summaries`, `GET /memory/projects`, `GET /memory/projects/{project_name}`, `GET /memory/pinned`, `POST /memory/pin`, `GET /memory/concepts` | Activity log queries, FAISS semantic search, daily/weekly summaries, and pinned items |
| **Context** | `GET /context/`, `GET /context/status`, `GET /context/projects`, `GET /context/recent`, `GET /context/week` | RAG prompt context inspection |
| **Actions** | `POST /actions/open-app`, `POST /actions/open-file`, `POST /actions/open-url`, `GET /actions/system-info`, `GET /actions/open-windows`, `POST /actions/dispatch` | Direct system action endpoints |
| **Privacy & Retention** | `GET /privacy/settings`, `POST /privacy/exclude-app`, `DELETE /privacy/exclude-app/{app_name}`, `POST /privacy/keyword`, `DELETE /privacy/keyword/{keyword}`, `POST /retention/cleanup`, `GET /retention/status` | App/title filtering rules and TTL pruning of SQLite + FAISS entries |
