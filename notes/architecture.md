# Jarvis Core — Architecture & Technical Design

## 1. System Overview

Jarvis Core is a local, privacy-first AI operating layer designed for Windows. It continuously monitors the active working environment, structures historical activity into a semantic vector memory store, and enables both context-aware conversational AI (via local LLMs) and natural language system action execution.

---

## 2. Component Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                             Jarvis Client Layer                             │
│                                                                             │
│  ┌────────────────────────┐  ┌──────────────────┐  ┌─────────────────────┐  │
│  │   Interactive CLI      │  │  PyQt6 Overlay   │  │  External Apps      │  │
│  │      (main.py)         │  │ (run_overlay.py) │  │  (via REST API)     │  │
│  └───────────┬────────────┘  └────────┬─────────┘  └──────────┬──────────┘  │
└──────────────┼────────────────────────┼───────────────────────┼─────────────┘
               │                        │                       │
               ▼                        ▼                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          FastAPI Middleware Layer                           │
│  • API Key Authentication (`api/middleware.py`)                             │
│  • Token Bucket Rate Limiting (`api/rate_limiter.py`)                       │
│  • Request/Response Structured Logging (`api/logging_middleware.py`)        │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                             Core Engine Layer                               │
│                                                                             │
│  ┌─────────────────────────┐                 ┌───────────────────────────┐  │
│  │    ActivityTracker      │ ──────────────▶ │      PrivacyManager       │  │
│  │  • pywin32 window poll  │   (Filters)     │  • App exclusion list     │  │
│  │  • Process resolution   │                 │  • Title redaction regex  │  │
│  └───────────┬─────────────┘                 └───────────────────────────┘  │
│              │                                                              │
│              ▼                                                              │
│  ┌─────────────────────────┐                 ┌───────────────────────────┐  │
│  │     ProjectManager      │                 │     MemoryRetention       │  │
│  │  • Regex heuristics     │                 │  • Configurable TTL       │  │
│  │  • File path extraction │                 │  • SQLite & FAISS cleanup │  │
│  └───────────┬─────────────┘                 └───────────────────────────┘  │
│              │                                                              │
│              ▼                                                              │
│  ┌───────────────────────────────────────────────────────────────────────┐  │
│  │                       Memory Layer (SQLite)                           │  │
│  │  • activity_log   • projects    • project_files                       │  │
│  │  • daily_summaries • weekly_summaries • concepts                      │  │
│  └───────────┬───────────────────────────────────────────────────────────┘  │
│              │                                                              │
│              ├──────────────────────────────────┐                           │
│              ▼                                  ▼                           │
│  ┌─────────────────────────┐       ┌─────────────────────────┐              │
│  │    EmbeddingPipeline    │       │     DailySummarizer     │              │
│  │  • all-MiniLM-L6-v2     │       │  • Daily rollups        │              │
│  │  • FAISS IndexFlatL2    │       │  • Weekly synthesis     │              │
│  │  • Metadata mapping     │       │  • Concept extraction   │              │
│  └───────────┬─────────────┘       └────────────┬────────────┘              │
│              │                                  │                           │
│              └─────────────────┬────────────────┘                           │
│                                ▼                                            │
│  ┌───────────────────────────────────────────────────────────────────────┐  │
│  │                        ContextBuilder (RAG)                           │  │
│  │  • Assembles today's stats + semantic search + project context        │  │
│  │  • Enforces context window token limits (tiktoken / approximation)    │  │
│  └─────────────────────────────┬─────────────────────────────────────────┘  │
│                                │                                            │
│                                ▼                                            │
│  ┌───────────────────────────────────────────────────────────────────────┐  │
│  │                     Action & Intelligence Layer                       │  │
│  │                                                                       │  │
│  │   ┌─────────────────────┐            ┌────────────────────────────┐   │  │
│  │   │  IntentClassifier   │ ─────────▶ │      ActionDispatcher      │   │  │
│  │   │  • Regex fast path  │            │  • Direct execution engine │   │  │
│  │   │  • LLM tool-calling │            │  • Safety confirmations    │   │  │
│  │   └─────────────────────┘            └─────────────┬──────────────┘   │  │
│  │                                                    │                  │  │
│  │                     ┌──────────────────────────────┴──────────────┐   │  │
│  │                     ▼                                             ▼   │  │
│  │        ┌────────────────────────┐                   ┌─────────────┐   │  │
│  │        │    WorkspaceManager    │                   │ System API  │   │  │
│  │        │ • Presets & Snapshots  │                   │ • Win32     │   │  │
│  │        │ • Multi-app launching  │                   │ • psutil    │   │  │
│  │        └────────────────────────┘                   └─────────────┘   │  │
│  └───────────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Data Flow & Subsystems

### 3.1 Activity Tracking & Privacy Redaction
1. `ActivityTracker` runs a background thread polling `win32gui.GetForegroundWindow()` every 30s.
2. The active window title and process path are extracted.
3. `PrivacyManager.should_track(app, title)` checks:
   - If the application name is in `excluded_apps` (e.g. 1Password), tracking is immediately skipped.
   - If the window title contains any `excluded_title_keywords` (e.g. "password", "incognito"), the title is redacted to `[REDACTED]` before storage.
4. `ProjectManager` matches window titles against common workspace patterns (VS Code, Visual Studio, JetBrains, Terminal paths) and updates active project registries and open files.
5. Filtered activities are committed to the SQLite database via `Memory.log_activity()`.

### 3.2 Semantic Indexing & Vector Search
1. Unindexed entries in SQLite (`activity_log` where `embedded = 0`) are batched by `EmbeddingPipeline`.
2. Text representations are normalized into semantic chunks (e.g., `"Working on project X in Visual Studio Code editing file Y"`).
3. The `sentence-transformers` model (`all-MiniLM-L6-v2`) converts text into 384-dimensional dense vectors.
4. Embeddings are added to FAISS (`IndexFlatL2`), and vector IDs are mapped in `embeddings/metadata.json`.

### 3.3 Intent Classification & Action Dispatch Pipeline
User requests undergo a two-tier intent routing pipeline:
1. **Fast-path Regex / Heuristics**: Direct commands (e.g., `"open chrome"`, `"launch workspace code"`, `"snapshot workspace test"`, `"summarize today"`) bypass LLM latency.
2. **LLM Tool-Calling Classification**: Natural language queries (e.g., `"Could you bring up my development tools and check how much RAM is free?"`) are classified via structured JSON schema against available tools (`open_app`, `open_url`, `system_info`, `launch_workspace`, `search_memory`, `chat`).
3. **Safety Checks**: Potentially destructive operations require user confirmation before execution.

### 3.4 Storage Architecture

| Store | Location | Description |
|-------|----------|-------------|
| **SQLite DB** | `jarvis_memory.db` | Primary relational store: `activity_log`, `projects`, `project_files`, `daily_summaries`, `weekly_summaries`, `concepts` |
| **FAISS Index** | `embeddings/faiss.index` | 384-dimensional L2 distance index for fast semantic lookup |
| **Vector Metadata**| `embeddings/metadata.json` | JSON mapping of FAISS vector indices to activity IDs and texts |
| **Workspaces** | `workspaces.json` | JSON configuration of named application sets |
| **Privacy Rules** | `privacy.json` | Application exclusion lists and redaction keyword patterns |
| **Configuration** | `config.json` + `.env` | System runtime parameters and API credentials |

---

## 4. Background Scheduling (APScheduler)

`JarvisScheduler` maintains scheduled cron and interval tasks:
- **Embedding Sync**: Every 15 minutes, indexes new database entries into FAISS.
- **Daily Summary**: Every night at 23:30, aggregates the day's activity log and generates a natural language summary via Ollama.
- **Weekly Synthesis**: Every Sunday at 23:45, consolidates daily summaries and extracts technical concepts.
- **Retention Cleanup**: Configured to periodically prune SQLite records and FAISS vectors beyond `memory_retention_days`.