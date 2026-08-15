from fastapi import APIRouter, Depends, Query
from typing import Optional

from api.dependencies import (
    get_context_builder, get_tracker, get_pipeline
)
from jarvis.context import ContextBuilder
from jarvis.tracker import ActivityTracker
from jarvis.pipeline import EmbeddingPipeline

router = APIRouter()


@router.get("/")
async def get_context(
    q: Optional[str] = Query(None, description="Query to build context for"),
    context_builder: ContextBuilder = Depends(get_context_builder)
):
    """
    Get the current context Jarvis would inject for a given query.
    Useful for debugging what the LLM sees before responding.
    """
    query = q or "what am I working on?"
    context = context_builder.build_prompt_context(query)

    return {
        "query": query,
        "context": context,
        "has_context": context is not None
    }


@router.get("/status")
async def get_system_status(
    tracker: ActivityTracker = Depends(get_tracker),
    pipeline: EmbeddingPipeline = Depends(get_pipeline)
):
    """
    Get full system status — tracker, embedder, and index info.
    """
    tracker_status = tracker.get_status()

    return {
        "tracker": tracker_status,
        "embedder": {
            "index_size": pipeline.embedder.get_index_size(),
            "model": pipeline.embedder.model.get_sentence_embedding_dimension()
            if hasattr(pipeline.embedder, 'model') else None
        },
        "system": "online"
    }


@router.get("/projects")
async def get_project_context(
    context_builder: ContextBuilder = Depends(get_context_builder)
):
    """Get the project context that would be injected into prompts."""
    project_ctx = context_builder.project_manager.get_current_project_context()

    return {
        "project_context": project_ctx,
        "has_projects": project_ctx is not None
    }


@router.get("/recent")
async def get_recent_context(
    hours: int = Query(24, ge=1, le=168, description="Hours to look back"),
    context_builder: ContextBuilder = Depends(get_context_builder)
):
    """Get recent activity context for the last N hours."""
    recent = context_builder.get_recent_context(hours=hours)

    return {
        "hours": hours,
        "context": recent,
        "has_context": recent is not None
    }


@router.get("/week")
async def get_week_overview(
    context_builder: ContextBuilder = Depends(get_context_builder)
):
    """Get the weekly summary overview."""
    overview = context_builder.summarizer.get_week_overview()

    return {
        "week_overview": overview,
        "has_summaries": overview is not None
    }