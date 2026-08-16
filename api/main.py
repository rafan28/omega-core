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

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Startup and shutdown logic.
    Code before yield runs on startup.
    Code after yield runs on shutdown.
    """
    global tracker, memory, pipeline, context_builder
    global summarizer, scheduler, project_manager

    print("[API] Starting Jarvis Core...")

    # Initialize all components
    memory = Memory()
    pipeline = EmbeddingPipeline()
    context_builder = ContextBuilder()
    summarizer = DailySummarizer()
    project_manager = ProjectManager()

    # Start tracker
    tracker = ActivityTracker(
        poll_interval=get("tracker_poll_interval", 30)
    )
    tracker.start()

    # Start scheduler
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
    scheduler.start()

    print("[API] Jarvis Core online.")
    yield  # API is now running and handling requests

    # Shutdown
    print("[API] Shutting down...")
    tracker.stop()
    scheduler.stop()
    print("[API] Shutdown complete.")


# ─── App creation ─────────────────────────────────────────────────

app = FastAPI(
    title="Jarvis Core API",
    description="Local AI operating layer for Windows",
    version="0.1.0",
    lifespan=lifespan
)

# Allow requests from any origin (needed for future UI)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(APIKeyMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(RateLimiterMiddleware, requests_per_minute=60)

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

app.include_router(chat.router, prefix="/chat", tags=["Chat"])
app.include_router(memory_routes.router, prefix="/memory", tags=["Memory"])
app.include_router(context.router, prefix="/context", tags=["Context"])


# ─── Root endpoint ────────────────────────────────────────────────

@app.get("/")
async def root():
    return {
        "name": "Jarvis Core API",
        "version": "0.1.0",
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

    return health_status