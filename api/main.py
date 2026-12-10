"""
Jarvis Core — FastAPI Application.

Main API server that exposes Jarvis functionality via REST endpoints.
Manages component lifecycle, middleware, and route registration.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from jarvis.tracker import ActivityTracker
from jarvis.memory import Memory
from jarvis.pipeline import EmbeddingPipeline
from jarvis.context import ContextBuilder
from jarvis.summarizer import DailySummarizer
from jarvis.scheduler import JarvisScheduler
from jarvis.projects import ProjectManager
from jarvis.workspaces import WorkspaceManager
from jarvis.dispatcher import ActionDispatcher
from jarvis.retention import MemoryRetention
from jarvis.privacy import PrivacyManager
from jarvis.config import get
from api.middleware import APIKeyMiddleware
from api.logging_middleware import RequestLoggingMiddleware
from api.rate_limiter import RateLimiterMiddleware
from fastapi import Request as FastAPIRequest
from fastapi.responses import JSONResponse
from jarvis.logger import api_logger


# ─── Shared state ─────────────────────────────────────────────────
# These objects are created once and shared across all requests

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

@asynccontextmanager
async def lifespan(app: FastAPI):
    global tracker, memory, pipeline, context_builder
    global summarizer, scheduler, project_manager
    global workspace_manager, dispatcher, retention, privacy_manager

    print("[API] Starting Jarvis Core...")

    memory = Memory()
    pipeline = EmbeddingPipeline()  # created ONCE

    # Pass the shared pipeline in — no second load
    summarizer = DailySummarizer(pipeline=pipeline)
    context_builder = ContextBuilder(pipeline=pipeline)
    project_manager = ProjectManager()
    workspace_manager = WorkspaceManager()
    privacy_manager = PrivacyManager()

    # Action dispatcher
    dispatcher = ActionDispatcher(
        memory=memory,
        workspace_manager=workspace_manager,
        pipeline=pipeline,
    )

    # Memory retention
    retention = MemoryRetention(memory=memory, embedder=pipeline.embedder)

    tracker = ActivityTracker(poll_interval=get("tracker_poll_interval", 30))
    tracker.start()

    scheduler = JarvisScheduler()
    scheduler.schedule_daily_summary(
        summarizer,
        hour=get("summary_hour", 23),
        minute=get("summary_minute", 30)
    )
    scheduler.schedule_embed_sync(
        pipeline,
        interval_minutes=get("embed_sync_interval_minutes", 15)
    )
    if get("auto_cleanup", True):
        scheduler.schedule_weekly_cleanup(retention, hour=2, day_of_week="sun")
        scheduler.schedule_weekly_summary(summarizer, hour=3, day_of_week="sun")
    scheduler.start()

    print("[API] Jarvis Core online.")
    yield

    print("[API] Shutting down...")
    tracker.stop()
    scheduler.stop()
    print("[API] Shutdown complete.")


# ─── App creation ─────────────────────────────────────────────────

app = FastAPI(
    title="Jarvis Core API",
    description="Local AI operating layer for Windows",
    version="1.0.0",
    lifespan=lifespan
)

# Allow requests from any origin (needed for overlay UI)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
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

from fastapi.staticfiles import StaticFiles
import os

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
async def health():
    """
    Detailed health check.
    Returns status of all Jarvis components.
    """
    health_status = {
        "status": "healthy",
        "components": {}
    }

    # Check tracker
    try:
        status = tracker.get_status() if tracker else None
        health_status["components"]["tracker"] = {
            "status": "running" if status and status.get("status") == "running" else "stopped"
        }
    except Exception as e:
        health_status["components"]["tracker"] = {"status": "error", "detail": str(e)}

    # Check memory (SQLite)
    try:
        count = memory.get_activity_count() if memory else 0
        health_status["components"]["memory"] = {
            "status": "ok",
            "activity_entries": count
        }
    except Exception as e:
        health_status["components"]["memory"] = {"status": "error", "detail": str(e)}
        health_status["status"] = "degraded"

    # Check embedder
    try:
        size = pipeline.embedder.get_index_size() if pipeline else 0
        health_status["components"]["embedder"] = {
            "status": "ok",
            "index_size": size
        }
    except Exception as e:
        health_status["components"]["embedder"] = {"status": "error", "detail": str(e)}
        health_status["status"] = "degraded"

    # Check local Ollama availability (fast non-blocking check)
    try:
        from omega.ai.ollama_status import check_ollama_status
        health_status["components"]["ollama"] = check_ollama_status(timeout=0.4)
    except Exception as e:
        health_status["components"]["ollama"] = {"status": "error", "detail": str(e)}

    return health_status