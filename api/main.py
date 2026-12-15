"""
Jarvis Core — FastAPI Application.

Main API server that exposes Jarvis functionality via REST endpoints.
Uses staged startup initialization:
  - Stage A/B: Memory & FastAPI listen immediately, search warms asynchronously
  - Stage C: Activity tracking, embeddings, RAG context, and scheduler initialize lazily/in background
"""

import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request as FastAPIRequest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from jarvis.config import get
from jarvis.logger import api_logger
from jarvis.memory import Memory
from jarvis.privacy import PrivacyManager
from api.middleware import APIKeyMiddleware
from api.logging_middleware import RequestLoggingMiddleware
from api.rate_limiter import RateLimiterMiddleware

# Exported symbols kept at module scope for unit test patching (lazy-imported on first use)
EmbeddingPipeline = None
DailySummarizer = None
ContextBuilder = None
ProjectManager = None
WorkspaceManager = None
ActionDispatcher = None
MemoryRetention = None
ActivityTracker = None
JarvisScheduler = None


# ─── Shared state ─────────────────────────────────────────────────
# Initialized once and shared across all requests
tracker = None
memory = None
pipeline = None
context_builder = None
summarizer = None
scheduler = None
project_manager = None
workspace_manager = None
dispatcher = None
retention = None
privacy_manager = None

_init_lock = threading.RLock()
_shutdown_event = threading.Event()
_bg_init_thread = None


def ensure_memory():
    global memory
    if memory is None:
        with _init_lock:
            if memory is None:
                memory = Memory()
    return memory


def ensure_privacy_manager():
    global privacy_manager
    if privacy_manager is None:
        with _init_lock:
            if privacy_manager is None:
                privacy_manager = PrivacyManager()
    return privacy_manager


def ensure_project_manager():
    global project_manager, ProjectManager
    if project_manager is None:
        with _init_lock:
            if project_manager is None:
                if ProjectManager is None:
                    from jarvis.projects import ProjectManager as _PM
                    ProjectManager = _PM
                project_manager = ProjectManager()
    return project_manager


def ensure_workspace_manager(seed_defaults: bool = True):
    global workspace_manager, WorkspaceManager
    if workspace_manager is None:
        with _init_lock:
            if workspace_manager is None:
                if WorkspaceManager is None:
                    from jarvis.workspaces import WorkspaceManager as _WM
                    WorkspaceManager = _WM
                workspace_manager = WorkspaceManager(seed_defaults=seed_defaults)
    return workspace_manager


def ensure_pipeline():
    global pipeline, EmbeddingPipeline
    if pipeline is None:
        with _init_lock:
            if pipeline is None:
                if EmbeddingPipeline is None:
                    from jarvis.pipeline import EmbeddingPipeline as _EP
                    EmbeddingPipeline = _EP
                pipeline = EmbeddingPipeline()
    return pipeline


def ensure_summarizer():
    global summarizer, DailySummarizer
    if summarizer is None:
        with _init_lock:
            if summarizer is None:
                if DailySummarizer is None:
                    from jarvis.summarizer import DailySummarizer as _DS
                    DailySummarizer = _DS
                summarizer = DailySummarizer(pipeline=ensure_pipeline())
    return summarizer


def ensure_context_builder():
    global context_builder, ContextBuilder
    if context_builder is None:
        with _init_lock:
            if context_builder is None:
                if ContextBuilder is None:
                    from jarvis.context import ContextBuilder as _CB
                    ContextBuilder = _CB
                context_builder = ContextBuilder(pipeline=ensure_pipeline())
    return context_builder


def ensure_dispatcher():
    global dispatcher, ActionDispatcher
    if dispatcher is None:
        with _init_lock:
            if dispatcher is None:
                if ActionDispatcher is None:
                    from jarvis.dispatcher import ActionDispatcher as _AD
                    ActionDispatcher = _AD
                dispatcher = ActionDispatcher(
                    memory=ensure_memory(),
                    workspace_manager=ensure_workspace_manager(),
                    pipeline=ensure_pipeline(),
                )
    return dispatcher


def ensure_retention():
    global retention, MemoryRetention
    if retention is None:
        with _init_lock:
            if retention is None:
                if MemoryRetention is None:
                    from jarvis.retention import MemoryRetention as _MR
                    MemoryRetention = _MR
                p = ensure_pipeline()
                retention = MemoryRetention(memory=ensure_memory(), embedder=p.embedder)
    return retention


def ensure_tracker():
    global tracker, ActivityTracker
    if tracker is None:
        with _init_lock:
            if tracker is None:
                if ActivityTracker is None:
                    from jarvis.tracker import ActivityTracker as _AT
                    ActivityTracker = _AT
                tracker = ActivityTracker(poll_interval=get("tracker_poll_interval", 30))
    return tracker


def _staged_background_init():
    """Stage B & Stage C background initialization so Uvicorn binds port 8000 without blocking."""
    try:
        if _shutdown_event.is_set():
            return
        # Stage B1: Pre-warm launcher SearchService (reads fast cache in <20ms, refreshes async)
        from omega.service import get_omega_service
        get_omega_service(api_key=get("api_key", "") or "").search  # triggers SearchService.__init__

        if _shutdown_event.is_set():
            return
        # Stage B2: Workspace manager & default seeding
        wm = ensure_workspace_manager(seed_defaults=False)
        try:
            wm._ensure_preconfigured_workspaces()
        except Exception as e:
            api_logger.debug(f"Background workspace seeding note: {e}")

        if _shutdown_event.is_set():
            return
        # Stage B3: Foreground activity tracker
        t = ensure_tracker()
        t.start()

        # Brief yield so launcher search traffic settles before Stage C AI/Scheduler init
        if _shutdown_event.wait(0.15):
            return

        # Stage C: Deferred AI pipeline, RAG components, and scheduler
        ensure_project_manager()
        p = ensure_pipeline()
        s = ensure_summarizer()
        ensure_context_builder()
        ensure_dispatcher()
        r = ensure_retention()

        if _shutdown_event.is_set():
            return
        global scheduler, JarvisScheduler
        with _init_lock:
            if scheduler is None and not _shutdown_event.is_set():
                if JarvisScheduler is None:
                    from jarvis.scheduler import JarvisScheduler as _JS
                    JarvisScheduler = _JS
                scheduler = JarvisScheduler()
                scheduler.schedule_daily_summary(
                    s,
                    hour=get("summary_hour", 23),
                    minute=get("summary_minute", 30),
                )
                scheduler.schedule_embed_sync(
                    p,
                    interval_minutes=get("embed_sync_interval_minutes", 15),
                )
                if get("auto_cleanup", True):
                    scheduler.schedule_weekly_cleanup(r, hour=2, day_of_week="sun")
                    scheduler.schedule_weekly_summary(s, hour=3, day_of_week="sun")
                scheduler.start()
        print("[API] Stage B/C background initialization complete.")
    except Exception as e:
        api_logger.warning(f"Staged background initialization error: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global tracker, memory, pipeline, context_builder
    global summarizer, scheduler, project_manager
    global workspace_manager, dispatcher, retention, privacy_manager
    global _bg_init_thread

    print("[API] Starting Jarvis Core (staged fast boot)...")
    _shutdown_event.clear()

    # Reset singletons so each lifespan lifecycle (including isolated TestClient runs) gets clean instances
    with _init_lock:
        tracker = None
        memory = None
        pipeline = None
        context_builder = None
        summarizer = None
        scheduler = None
        project_manager = None
        workspace_manager = None
        dispatcher = None
        retention = None
        privacy_manager = None

    # Stage A/B minimal sync startup: SQLite + privacy settings (~35ms)
    ensure_memory()
    ensure_privacy_manager()

    _bg_init_thread = threading.Thread(
        target=_staged_background_init,
        daemon=True,
        name="omega-staged-init",
    )
    _bg_init_thread.start()

    print("[API] Jarvis Core online.")
    yield

    print("[API] Shutting down...")
    _shutdown_event.set()
    if _bg_init_thread and _bg_init_thread.is_alive():
        _bg_init_thread.join(timeout=2.5)
    if tracker:
        tracker.stop()
    if scheduler:
        scheduler.stop()
    print("[API] Shutdown complete.")


# ─── App creation ─────────────────────────────────────────────────

app = FastAPI(
    title="Jarvis Core API",
    description="Local AI operating layer for Windows",
    version="1.0.0",
    lifespan=lifespan
)

ALLOWED_CORS_ORIGINS = [
    "http://tauri.localhost",
    "https://tauri.localhost",
    "tauri://localhost",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
]

# Restrict cross-origin access strictly to Omega's Tauri shell and local dev/API origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
)
app.add_middleware(APIKeyMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(RateLimiterMiddleware, requests_per_minute=300)


@app.exception_handler(Exception)
async def global_exception_handler(request: FastAPIRequest, exc: Exception):
    """Catch all unhandled exceptions and return clean error responses."""
    api_logger.error(
        f"Unhandled error on {request.method} {request.url.path}: "
        f"{type(exc).__name__}: {str(exc)}"
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error",
            "type": type(exc).__name__
        }
    )


# ─── Import routes ────────────────────────────────────────────────

from api.routes import chat, memory as memory_routes, context
from api.routes import workspaces as workspace_routes
from api.routes import actions as action_routes
from api.routes import privacy as privacy_routes
from api.routes import retention as retention_routes
from api.routes import omega as omega_routes
from api.routes import document as document_routes

app.include_router(chat.router, prefix="/chat", tags=["Chat"])
app.include_router(memory_routes.router, prefix="/memory", tags=["Memory"])
app.include_router(context.router, prefix="/context", tags=["Context"])
app.include_router(workspace_routes.router, prefix="/workspaces", tags=["Workspaces"])
app.include_router(action_routes.router, prefix="/actions", tags=["Actions"])
app.include_router(privacy_routes.router, prefix="/privacy", tags=["Privacy"])
app.include_router(retention_routes.router, prefix="/retention", tags=["Retention"])
app.include_router(omega_routes.router, prefix="/omega", tags=["Omega"])
app.include_router(document_routes.router, prefix="/omega/document", tags=["Document Analysis"])
app.include_router(document_routes.router, prefix="/document", tags=["Document Analysis"])

# Mount VoidShare frontend if present
if os.path.isdir("frontend"):
    app.mount("/app", StaticFiles(directory="frontend", html=True), name="frontend")


# ─── Root endpoint ────────────────────────────────────────────────

@app.get("/")
async def root():
    """Root endpoint with API info."""
    return {
        "name": "Jarvis Core API",
        "version": "1.0.0",
        "status": "online",
        "docs": "/docs"
    }


@app.get("/health")
async def health(include_ai: bool = False):
    """
    Fast health check.
    Ollama probing is deferred to /omega/ai/status (or include_ai=true) so launcher startup stays instant.
    """
    health_status = {
        "status": "healthy",
        "components": {}
    }

    # Check tracker
    try:
        status = tracker.get_status() if tracker else None
        health_status["components"]["tracker"] = {
            "status": "running" if status and status.get("status") == "running" else "starting"
        }
    except Exception as e:
        health_status["components"]["tracker"] = {"status": "error", "detail": str(e)}

    # Check memory (SQLite)
    try:
        mem = ensure_memory()
        count = mem.get_activity_count() if mem else 0
        health_status["components"]["memory"] = {
            "status": "ok",
            "activity_entries": count
        }
    except Exception as e:
        health_status["components"]["memory"] = {"status": "error", "detail": str(e)}
        health_status["status"] = "degraded"

    # Check embedder without triggering eager faiss/model load
    try:
        size = pipeline.embedder.get_index_size() if pipeline else 0
        health_status["components"]["embedder"] = {
            "status": "ok" if pipeline else "deferred",
            "index_size": size
        }
    except Exception as e:
        health_status["components"]["embedder"] = {"status": "error", "detail": str(e)}
        health_status["status"] = "degraded"

    if include_ai:
        try:
            from omega.ai.ollama_status import check_ollama_status
            health_status["components"]["ollama"] = check_ollama_status(timeout=0.4)
        except Exception as e:
            health_status["components"]["ollama"] = {"status": "error", "detail": str(e)}
    else:
        health_status["components"]["ollama"] = {"status": "deferred"}

    return health_status
