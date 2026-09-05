# Changelog

All notable changes to the Jarvis Core project are documented in this file.

The project follows a 30-day sprint structure from foundation to a production-grade local AI operating layer.

---

## [1.0.0] - 2026-09-05 (Days 1–30 Completion)

### Phase 1: Core Foundation & Activity Tracking (Days 1–8)
- **Day 1: Project Setup & Ollama Wrapper** — Initialized repository, Python environment, and streaming Ollama chat client with multi-turn support.
- **Day 2: Windows Activity Tracking** — Built `ActivityTracker` using `pywin32` polling foreground windows and process metadata.
- **Day 3: SQLite Memory Store** — Created `Memory` layer for logging raw activity events, window transitions, and session duration.
- **Day 4: Project Registry & File Heuristics** — Implemented `ProjectManager` to parse window titles and detect active development workspaces and files.
- **Day 5: Semantic Embeddings** — Integrated `sentence-transformers` (`all-MiniLM-L6-v2`) and local vector embeddings.
- **Day 6: Vector Database via FAISS** — Added `Embedder` using FAISS `IndexFlatL2` and disk-persisted vector metadata index.
- **Day 7: Context Assembly & RAG Pipeline** — Implemented `ContextBuilder` combining today's stats, recent summaries, and top-5 FAISS semantic matches into LLM prompt context.
- **Day 8: Daily AI Summarizer & Background Scheduler** — Added `DailySummarizer` and `JarvisScheduler` (APScheduler) for automated nightly rollups and periodic embedding syncing.

### Phase 2: REST API & Production Hardening (Days 9–16)
- **Day 9: FastAPI Infrastructure** — Built core API structure, router definitions, and lifespan event manager for single-instance models.
- **Day 10: API Security & Authentication** — Implemented header-based `X-API-Key` authentication middleware and environment variable credential loading.
- **Day 11: Rate Limiting & Request Throttling** — Added token-bucket rate limiter middleware per client IP.
- **Day 12: Structured Logging Middleware** — Added per-request logging with unique request IDs, execution timers, and HTTP status codes.
- **Day 13: Memory & Context Endpoints** — Exposed endpoints for recent history, date queries, statistics, semantic search, and RAG context blocks.
- **Day 14: Chat API with Streaming** — Implemented conversational API with context injection and history clearing.
- **Day 15: Unit Testing & Fixtures** — Created test suite covering API auth, rate limiting, and memory endpoints using `pytest`.
- **Day 16: API Integration Testing** — Added end-to-end integration tests with temporary database isolation.

### Phase 3: Action Engine, Workspaces & UI HUD (Days 17–23)
- **Day 17: System Action Execution** — Implemented system action primitives: `open_app`, `open_url`, `system_info`, and safety confirmation gates.
- **Day 18: Workspace Management** — Added `WorkspaceManager` with JSON presets, application launch sets, and snapshotting open windows.
- **Day 19: Intent Classification** — Built two-tier `IntentClassifier` combining fast-path regex parsing and LLM tool calling.
- **Day 20: Action Dispatcher** — Connected intent classifier to direct action execution and confirmation loops.
- **Day 21: Spotlight Desktop HUD (Overlay)** — Built floating `PyQt6` overlay triggered globally via `Ctrl+Shift+Space`.
- **Day 22: Overlay API Integration** — Connected overlay UI to backend FastAPI chat and dispatch endpoints with asynchronous threading.
- **Day 23: CLI & Command Line Integration** — Integrated action dispatcher, workspace management, and privacy commands directly into `main.py`.

### Phase 4: Privacy, Retention, Docker & Polish (Days 24–30)
- **Day 24: Comprehensive Unit Tests** — Created unit test suites for `WorkspaceManager` (16 tests) and system actions (19 tests).
- **Day 25: Privacy & Memory Retention APIs** — Added `PrivacyManager` (app exclusions and title redaction), `MemoryRetention` cleanup engine, and corresponding FastAPI routes.
- **Day 26: Full Integration Test Suite** — Expanded integration tests to cover privacy settings, app exclusions, title keywords, dry-run retention, and live cleanup (35 integration tests).
- **Day 27: Containerization & Deployment** — Built slim `Dockerfile` (optimized for API server), `docker-compose.yml` with healthchecks, and `.dockerignore`.
- **Day 28: Architecture Documentation** — Documented full component diagrams, data flows, storage schemas, and lifecycle hooks in `notes/architecture.md`.
- **Day 29: Portfolio & README Polish** — Published comprehensive `README.md` with features, architecture diagram, API reference, configuration, and testing guide.
- **Day 30: Final Release & Quality Verification** — Verified 100% test pass rate (156 passing tests) across the entire codebase.
