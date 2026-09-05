# Jarvis Core

[![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.tiangolo.com/)
[![FAISS](https://img.shields.io/badge/FAISS-CPU-orange.svg)](https://github.com/facebookresearch/faiss)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A local, privacy-first AI operating layer for Windows that understands what you're working on, remembers your activity, and helps you continue, search, automate tasks, and switch workspaces using natural language.

---

## Key Features

- 🧠 **Semantic Activity Memory**: Automatically logs active Windows foreground applications and files, embedding history with `sentence-transformers` (`all-MiniLM-L6-v2`) and vector search via **FAISS**.
- 💬 **RAG Chat & LLM Integration**: Uses local Ollama LLMs (e.g. `llama3.2`) with streaming and multi-turn context retrieval tailored to your recent projects and tasks.
- ⚡ **Natural Language Action Engine**: Dispatches system actions (opening apps, URLs, capturing workspace snapshots, querying system metrics) via intent classification.
- 🗂️ **Workspace Management**: Group applications into named workspaces (`code`, `research`, `design`) and launch or restore them with a single voice or text prompt.
- 🛡️ **Privacy & Redaction Engine**: Exclude specific apps (e.g., password managers) and automatically redact sensitive window titles (e.g., incognito, passwords) before logging.
- 🧹 **Automated Retention & Cleanup**: Configurable retention policies (default 30 days) with scheduled memory vacuuming and FAISS vector pruning.
- 💡 **Learning Concepts & Summaries**: Extracts key technical concepts and generates daily/weekly AI summaries of your development sessions.
- 🖥️ **Spotlight Desktop Overlay**: Floating HUD (`PyQt6`) accessible globally via `Ctrl+Shift+Space` for instant access anywhere on Windows.
- 🌐 **Production FastAPI REST API**: 20+ documented endpoints protected with API key authentication, rate limiting, and request logging.
- 🐳 **Docker Ready**: Standalone container deployment for the API server with health checks and volume persistence.

---

## System Architecture

```
                               ┌───────────────────────────┐
                               │     Desktop HUD Overlay   │ (Ctrl+Shift+Space)
                               │         (PyQt6)           │
                               └─────────────┬─────────────┘
                                             │ HTTP / IPC
┌───────────────────────────┐  Poller        ▼
│ Windows Foreground Window │ ────────▶ ActivityTracker ────▶ PrivacyManager
└───────────────────────────┘                │                 (Exclusions/Redactions)
                                             ▼
                                          Memory (SQLite)
                                        ┌────┴────┐
                                        ▼         ▼
┌──────────────────┐           EmbeddingPipeline   DailySummarizer
│ Ollama Local LLM │                 │ FAISS             │
└────────┬─────────┘                 ▼                   ▼
         ▲                    ContextBuilder     Weekly Summaries & Concepts
         │                           │
         └───────────────────────────┤
                                     ▼
                          ActionDispatcher / IntentClassifier
                         ┌───────────┴───────────┐
                         ▼                       ▼
                   System Actions       WorkspaceManager
                   (Apps, URLs, Stats)  (Presets & Restore)
```

---

## Quick Start

### 1. Prerequisites
- **Python 3.11+**
- **[Ollama](https://ollama.com/)** installed and running:
  ```bash
  ollama pull llama3.2
  ```

### 2. Local Installation (Windows)
```powershell
# Clone repository
git clone https://github.com/YOUR_USERNAME/jarvis-core.git
cd jarvis-core

# Create virtual environment
python -m venv venv
.\venv\Scripts\activate

# Install all dependencies
pip install -r requirements.txt

# Copy and configure environment variables
cp .env.example .env
```

### 3. Running Jarvis

#### Interactive CLI & Tracker:
```powershell
python main.py
```

#### FastAPI Backend Server:
```powershell
uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```
Interactive Swagger docs will be available at: `http://127.0.0.1:8000/docs`.

#### Floating Desktop Overlay:
```powershell
python run_overlay.py
```
*Press `Ctrl+Shift+Space` anytime to summon Jarvis.*

---

## Docker Deployment

The API backend can be deployed in a lightweight Linux container.

```bash
# Build and run with Docker Compose
docker-compose up -d --build

# Check logs
docker-compose logs -f jarvis-api
```

---

## CLI Commands

| Command | Description |
|---------|-------------|
| `embed` | Index unindexed activity into FAISS vector database |
| `search <query>` | Perform semantic search over activity memory |
| `recent` | View recent activity entries |
| `projects` | List all discovered projects and active file counts |
| `project <name>` | View detailed history and files for a project |
| `workspace list` | Show all configured workspaces |
| `workspace launch <name>` | Launch apps in workspace |
| `workspace snapshot <name>` | Save current running apps into workspace |
| `privacy status` | View excluded apps and title redaction keywords |
| `privacy exclude <app>` | Exclude an app from being tracked |
| `cleanup [--dry-run]` | Prune memory entries older than retention window |
| `summarize` | Trigger today's AI summary generation |
| `summaries` | View recent AI summaries |
| `concepts` | List extracted technical learning concepts |
| `status` | Show tracker and background scheduler status |
| `tokens` | Show current context token usage |

---

## REST API Reference

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| `GET` | `/` | API status and component health | No |
| `GET` | `/health` | Healthcheck endpoint for monitoring | No |
| `POST` | `/chat` | Send message to LLM (with RAG context) | Yes |
| `GET` | `/chat/history` | Retrieve conversation history | Yes |
| `DELETE` | `/chat/history` | Clear active conversation history | Yes |
| `GET` | `/memory/recent` | Get recent tracked activity entries | Yes |
| `GET` | `/memory/today` | Get today's activity log | Yes |
| `GET` | `/memory/date/{date}` | Get activity for specific `YYYY-MM-DD` | Yes |
| `GET` | `/memory/stats` | Activity statistics & top applications | Yes |
| `POST` | `/memory/embed` | Trigger FAISS embedding synchronization | Yes |
| `GET` | `/memory/search` | Semantic vector search | Yes |
| `GET` | `/memory/pinned` | Get pinned memories | Yes |
| `POST` | `/memory/pin` | Pin an activity to memory | Yes |
| `GET` | `/memory/concepts` | Get technical learning concepts | Yes |
| `GET` | `/context` | Get compiled RAG context block | Yes |
| `GET` | `/workspaces` | List all registered workspaces | Yes |
| `POST` | `/workspaces` | Create or update workspace | Yes |
| `POST` | `/workspaces/{name}/launch` | Launch all applications in workspace | Yes |
| `POST` | `/workspaces/snapshot` | Snapshot open apps to workspace | Yes |
| `DELETE` | `/workspaces/{name}` | Delete workspace | Yes |
| `POST` | `/actions/dispatch` | Classify and dispatch natural language action | Yes |
| `GET` | `/privacy/settings` | Get privacy rules and exclusions | Yes |
| `POST` | `/privacy/exclude-app` | Add app to exclusion blacklist | Yes |
| `DELETE` | `/privacy/exclude-app/{app}` | Remove app from blacklist | Yes |
| `POST` | `/privacy/keyword` | Add title redaction keyword | Yes |
| `DELETE` | `/privacy/keyword/{kw}` | Remove title redaction keyword | Yes |
| `GET` | `/retention/status` | Memory age and retention stats | Yes |
| `POST` | `/retention/cleanup` | Run retention cleanup (supports `?dry_run=true`) | Yes |

*Authentication header: `X-API-Key: <your-api-key>`*

---

## Testing

Jarvis Core includes an extensive automated test suite covering unit tests, intent classification, workspace management, privacy redaction, and end-to-end FastAPI integration.

```powershell
# Run the complete test suite
pytest -v

# Run fast unit tests only
pytest tests/test_workspaces.py tests/test_actions.py tests/test_privacy.py tests/test_intent.py -v

# Run API integration tests
pytest tests/test_api_integration.py -v
```

---

## Configuration

Configuration can be customized via `config.json` or by setting `JARVIS_*` environment variables in `.env`:

| Key | Env Var | Default | Description |
|-----|---------|---------|-------------|
| `model` | `JARVIS_MODEL` | `llama3.2` | Ollama model name |
| `max_context_tokens` | `JARVIS_MAX_CONTEXT_TOKENS` | `2048` | Maximum tokens for RAG injection |
| `tracker_poll_interval` | `JARVIS_TRACKER_POLL_INTERVAL` | `30` | Seconds between window polls |
| `embed_sync_interval_minutes` | `JARVIS_EMBED_SYNC_INTERVAL_MINUTES` | `15` | FAISS sync interval |
| `memory_retention_days` | `JARVIS_MEMORY_RETENTION_DAYS` | `30` | Days to keep historical records |
| `api_key` | `JARVIS_API_KEY` | `jarvis-dev-key...` | Secret key for REST API |
| `requests_per_minute` | `JARVIS_REQUESTS_PER_MINUTE` | `60` | API rate limiter threshold |

---

## License

MIT License © 2026 Jarvis Core Authors.