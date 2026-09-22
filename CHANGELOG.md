# Changelog

All notable changes to the Jarvis Core project are documented in this file.

The project follows a 30-day sprint structure from foundation to a production-grade local AI operating layer.

## [2.0.0] - 2026-09-22 (Omega v2 — Unified Backend + Liquid Glass Shell)

### Phase A: Unified Backend
- New `omega/` package: query router (search/action/ai/memory, deterministic-first), desktop `SearchService` with real `.lnk` resolution via COM, rapidfuzz fuzzy/alias/acronym matching, frequency+recency ranking, and `OmegaService` facade.
- New API namespace `/omega/*`: `search`, `router`, `plan`, `execute`, `launch`, `history`, `history/{id}/undo`.

### Phase B: Computer Control + Action Planner (safe set)
- `omega/computer/`: applications, windows (DPI-aware ops + snap), files (create/rename/move/copy/search — deletion permanently excluded), system (ms-settings deep links, pycaw volume/mute, screenshots), keyboard (validated, foreground-only, rate-limited).
- `omega/ai/planner.py`: Pydantic `ActionPlan` schema; LLM plans validated against a strict tool whitelist (hazard tools unrepresentable); permission tiers L1 auto / L2 confirm / L3 forbidden; deterministic fast paths so common commands never touch the LLM; hard 10s LLM timeout with graceful fallback.
- Executor with per-tool arg whitelisting + forbidden-arg veto; every action verified by re-reading system state.
- `ActionHistory`: threaded SQLite recorder, `action_history` + `usage_counts` tables, undo for rename/move/copy/volume.

### Phase C: Tauri 2 + React Shell (liquid glass)
- Frameless, always-on-top, transparent spotlight; global Alt+Space hotkey; tray with quit; hide-on-blur; API key read from config.json at runtime.
- Liquid-glass design system: backdrop blur + saturation, mask-composite hairline border, inner top highlight, dual shadows, single reserved accent, spring motion, reduced-motion + light-theme support. UI ships at ~3.3 kB gzipped.
- One palette, three states: capsule → results → AI (SSE streaming) / plan card (steps, risk chip, Run/Cancel, per-step verification).

### Phase D: Quality
- 45 new tests (planner, router, search scoring, history/undo, API smoke); suite at 202 passing.
- README rewritten to the Omega identity; conftest kills LLM calls in tests.

---

## [1.0.0] - 2026-09-05 (Days 1–30 Completion)

### Phase 1: Core Foundation & Activity Tracking (Days 1–8)
- [x] **Day 1: Project Setup & Ollama Wrapper** — Initialized repository, Python virtual environment, configuration manager (`jarvis/config.py`), structured logger (`jarvis/logger.py`), and streaming multi-turn Ollama chat client (`jarvis/chat.py`).
- [x] **Day 2: Windows Activity Tracking** — Built `ActivityTracker` (`jarvis/tracker.py`) using `pywin32` foreground window polling, active process metadata extraction, and duration tracking.
- [x] **Day 3: SQLite Memory Store** — Created relational persistence layer (`jarvis/memory.py`) with SQLite tables (`activity_log`, `projects`, `project_files`, `daily_summaries`, `weekly_summaries`, `concepts`).
- [x] **Day 4: Project Registry & File Heuristics** — Implemented `ProjectManager` (`jarvis/projects.py`) to parse IDE window titles (VS Code, JetBrains, Visual Studio) and record active development projects and file paths.
- [x] **Day 5: Semantic Embeddings** — Integrated `sentence-transformers` (`all-MiniLM-L6-v2`) in `Embedder` (`jarvis/embedder.py`) for generating 384-dimensional dense vector representations.
- [x] **Day 6: Vector Database via FAISS** — Added FAISS `IndexFlatL2` vector indexing, disk persistence (`embeddings/faiss.index`), metadata mapping (`embeddings/metadata.json`), and batch indexing pipeline (`jarvis/pipeline.py`).
- [x] **Day 7: Context Assembly & RAG Pipeline** — Implemented `ContextBuilder` (`jarvis/context.py`) combining today's live stats, recent daily summaries, and top-5 FAISS semantic matches into formatted LLM prompts with token budgeting.
- [x] **Day 8: Daily AI Summarizer & Background Scheduler** — Implemented `DailySummarizer` (`jarvis/summarizer.py`) for automated rollups and `JarvisScheduler` (`jarvis/scheduler.py` via APScheduler) for cron-based embedding syncing and nightly synthesis.

### Phase 2: REST API & Production Hardening (Days 9–16)
- [x] **Day 9: FastAPI Infrastructure** — Built production REST API server (`api/main.py`, `run_api.py`), dependency injection (`api/dependencies.py`), Pydantic models (`api/models.py`), and lifespan state management.
- [x] **Day 10: API Security & Authentication** — Implemented header-based `X-API-Key` authentication middleware (`api/middleware.py`) and secure environment variable credential loading.
- [x] **Day 11: Rate Limiting & Request Throttling** — Added IP-based token-bucket rate limiter middleware (`api/rate_limiter.py`) with configurable rates and burst limits.
- [x] **Day 12: Structured Logging Middleware** — Added per-request logging middleware (`api/logging_middleware.py`) with unique request IDs (`X-Request-ID`), execution timers, and HTTP status codes.
- [x] **Day 13: Memory & Context Endpoints** — Exposed REST routes (`api/routes/memory.py`, `api/routes/context.py`) for history, date queries, aggregated statistics, semantic vector search, and RAG context blocks.
- [x] **Day 14: Chat API with Streaming** — Implemented conversational chat endpoint (`api/routes/chat.py`) supporting both standard JSON responses and server-sent streaming with automatic context injection.
- [x] **Day 15: Unit Testing & Fixtures** — Created test suites covering configuration (`test_config.py`), database memory operations (`test_memory.py`), chat client (`test_chat.py`), and API authentication/rate limiting (`test_api.py`).
- [x] **Day 16: API Integration Testing** — Built comprehensive end-to-end integration test suite (`tests/test_api_integration.py`) utilizing isolated temporary test databases and FastAPI `TestClient`.

### Phase 3: Action Engine, Workspaces & UI HUD (Days 17–23)
- [x] **Day 17: System Action Execution** — Implemented system action primitives (`jarvis/actions.py`, `api/routes/actions.py`): `open_app`, `open_url`, `system_info`, `get_open_windows`, and permission confirmation gates.
- [x] **Day 18: Workspace Management** — Added `WorkspaceManager` (`jarvis/workspaces.py`, `api/routes/workspaces.py`) for named application launch sets, JSON presets (`workspaces.json`), and live window snapshotting.
- [x] **Day 19: Intent Classification** — Built two-tier `IntentClassifier` (`jarvis/intent.py`) combining fast-path regex command matching and LLM tool-calling JSON schema parsing.
- [x] **Day 20: Action Dispatcher** — Created `ActionDispatcher` (`jarvis/dispatcher.py`) integrating intent classification, action execution, safety confirmation dialogs, and fallback chat handling.
- [x] **Day 21: Spotlight Desktop HUD (Overlay)** — Built floating `PyQt6` desktop overlay (`jarvis/overlay.py`, `run_overlay.py`) featuring dark glassmorphic styling, chat history view, and global shortcut toggling (`Ctrl+Shift+Space`).
- [x] **Day 22: Overlay API Integration** — Connected desktop overlay to backend REST API endpoints (`/chat` and `/actions/dispatch`) with background worker threads (`QThread`) for smooth UI performance.
- [x] **Day 23: CLI & Command Line Integration** — Integrated action dispatching, workspace management, memory queries, and privacy controls into the unified interactive CLI (`main.py`).

### Phase 4: Privacy, Retention, Docker & Polish (Days 24–30)
- [x] **Day 24: Comprehensive Unit Tests** — Created dedicated unit test suites for `WorkspaceManager` (`test_workspaces.py`), `ActionDispatcher` (`test_dispatcher.py`), `IntentClassifier` (`test_intent.py`), and system actions (`test_actions.py`).
- [x] **Day 25: Privacy & Memory Retention APIs** — Added `PrivacyManager` (`jarvis/privacy.py`, `privacy.json` for app exclusions and title redactions), `MemoryRetention` (`jarvis/retention.py` for SQLite & FAISS TTL pruning), and corresponding FastAPI endpoints (`api/routes/privacy.py`, `api/routes/retention.py`).
- [x] **Day 26: Full Integration Test Suite** — Expanded integration tests to cover privacy exclusion enforcement, keyword title redaction, dry-run retention, and live database cleanup across 35 integration tests.
- [x] **Day 27: Containerization & Deployment** — Built containerized deployment configuration with slim `Dockerfile`, multi-service `docker-compose.yml` with healthchecks, and `.dockerignore`.
- [x] **Day 28: Architecture Documentation** — Authored complete technical design and architecture guide (`notes/architecture.md`) covering component diagrams, data flows, subsystem pipelines, and storage schemas.
- [x] **Day 29: Portfolio & README Polish** — Published comprehensive `README.md` with badges, ASCII architecture diagrams, API references, configuration guide, and test matrix.
- [x] **Day 30: Cross-Platform Hardening & Release Verification** — Added non-Windows safe import fallbacks in `jarvis/actions.py` and `jarvis/tracker.py`, frozen dependency lockfile (`requirements.txt`), and achieved 100% test pass rate across 156 test cases.
