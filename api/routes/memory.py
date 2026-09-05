from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Optional
from datetime import datetime

from api.models import (
    ActivityEntry, SearchResult, EmbedRequest,
    SummarizeRequest, SummarizeResponse, MemoryStats,
    PinMemoryRequest,
)
from api.dependencies import (
    get_memory, get_pipeline, get_summarizer, get_project_manager
)
from jarvis.memory import Memory
from jarvis.pipeline import EmbeddingPipeline
from jarvis.summarizer import DailySummarizer
from jarvis.projects import ProjectManager

router = APIRouter()


# ─── Activity Log ─────────────────────────────────────────────────

@router.get("/recent")
async def get_recent_activity(
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    offset: int = Query(0, ge=0, description="Items to skip"),
    app: Optional[str] = Query(None, description="Filter by app name"),
    project: Optional[str] = Query(None, description="Filter by project"),
    mem: Memory = Depends(get_memory)
):
    """
    Get recent activity entries with optional filtering and pagination.
    
    Example: GET /memory/recent?limit=10&offset=0&project=jarvis-core
    """
    entries = mem.get_recent_activity(
        limit=limit,
        offset=offset,
        app_name=app,
        project=project
    )
    total = mem.get_activity_count(app_name=app, project=project)

    return {
        "entries": entries,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": (offset + limit) < total
    }


@router.get("/today")
async def get_today_stats(mem: Memory = Depends(get_memory)):
    """Get activity statistics for today."""
    stats = mem.get_todays_summary_stats()
    today = datetime.now().strftime("%Y-%m-%d")
    entries = mem.get_activity_by_date(today)

    return {
        "date": today,
        "stats": stats,
        "entries": entries[:10]  # preview of today's entries
    }


@router.get("/date/{date_str}")
async def get_activity_by_date(
    date_str: str,
    mem: Memory = Depends(get_memory)
):
    """
    Get all activity for a specific date.
    
    Example: GET /memory/date/2025-01-15
    """
    # Validate date format
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid date format. Use YYYY-MM-DD."
        )

    entries = mem.get_activity_by_date(date_str)

    if not entries:
        return {"date": date_str, "entries": [], "total": 0}

    total_seconds = sum(e.get("duration_sec", 0) for e in entries)

    return {
        "date": date_str,
        "entries": entries,
        "total": len(entries),
        "total_seconds": total_seconds
    }


@router.get("/stats")
async def get_memory_stats(mem: Memory = Depends(get_memory)):
    """Get overall memory system statistics."""
    today_stats = mem.get_todays_summary_stats()
    total_count = mem.get_activity_count()
    projects = mem.get_all_projects()

    return {
        "total_activity_entries": total_count,
        "today": today_stats,
        "total_projects": len(projects),
        "projects": [p["name"] for p in projects[:10]]
    }


# ─── Search ───────────────────────────────────────────────────────

@router.get("/search")
async def search_memory(
    q: str = Query(..., min_length=1, description="Search query"),
    top_k: int = Query(5, ge=1, le=20, description="Number of results"),
    pipe: EmbeddingPipeline = Depends(get_pipeline)
):
    """
    Semantic search over activity history.
    
    Example: GET /memory/search?q=python+coding&top_k=5
    """
    if pipe.embedder.get_index_size() == 0:
        raise HTTPException(
            status_code=404,
            detail="No embeddings found. Run POST /memory/embed first."
        )

    results = pipe.search(q, top_k=top_k)
    return {
        "query": q,
        "results": results,
        "total_results": len(results),
        "index_size": pipe.embedder.get_index_size()
    }


@router.post("/embed")
async def embed_activity(
    request: EmbedRequest,
    pipe: EmbeddingPipeline = Depends(get_pipeline)
):
    """Embed recent activity entries for semantic search."""
    count = pipe.embed_recent(limit=request.limit)
    return {
        "embedded": count,
        "index_size": pipe.embedder.get_index_size(),
        "message": f"Successfully embedded {count} entries."
    }


# ─── Summaries ────────────────────────────────────────────────────

@router.post("/summarize", response_model=SummarizeResponse)
async def summarize_day(
    request: SummarizeRequest,
    summ: DailySummarizer = Depends(get_summarizer)
):
    """
    Generate and store a daily summary.
    Defaults to today if no date provided.
    """
    date_str = request.date or datetime.now().strftime("%Y-%m-%d")

    # Validate date if provided
    if request.date:
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Invalid date format. Use YYYY-MM-DD."
            )

    # Check if already exists
    existing = summ.memory.get_session_summary(date_str)
    if existing:
        return SummarizeResponse(
            date=date_str,
            summary=existing["summary"],
            already_existed=True
        )

    summary = summ.summarize_day(date_str)

    if not summary:
        raise HTTPException(
            status_code=404,
            detail=f"No activity found for {date_str} to summarize."
        )

    return SummarizeResponse(
        date=date_str,
        summary=summary,
        already_existed=False
    )


@router.get("/summaries")
async def get_summaries(
    days: int = Query(7, ge=1, le=30, description="Number of days to retrieve"),
    summ: DailySummarizer = Depends(get_summarizer)
):
    """Get daily summaries for the last N days."""
    summaries = summ.get_recent_summaries(days)
    return {
        "summaries": summaries,
        "total": len(summaries),
        "days_requested": days
    }


# ─── Projects ─────────────────────────────────────────────────────

@router.get("/projects")
async def get_projects(
    pm: ProjectManager = Depends(get_project_manager)
):
    """Get all tracked projects."""
    projects = pm.memory.get_all_projects()
    return {
        "projects": projects,
        "total": len(projects)
    }


@router.get("/projects/{project_name}")
async def get_project(
    project_name: str,
    pm: ProjectManager = Depends(get_project_manager)
):
    """Get details for a specific project including files worked on."""
    project = pm.memory.get_project(project_name)

    if not project:
        raise HTTPException(
            status_code=404,
            detail=f"Project '{project_name}' not found."
        )

    files = pm.memory.get_project_files(project_name, limit=20)

    return {
        "project": project,
        "files": files,
        "summary": pm.get_project_summary(project_name)
    }


# ─── Pinned Memories ──────────────────────────────────────────────

@router.get("/pinned")
async def get_pinned_memories(mem: Memory = Depends(get_memory)):
    """Get all pinned memories."""
    pinned = mem.get_pinned_memories()
    return {
        "pinned": pinned,
        "total": len(pinned),
    }


@router.post("/pin", status_code=201)
async def pin_memory(
    request: PinMemoryRequest,
    mem: Memory = Depends(get_memory),
):
    """Pin a memory so it is never deleted by retention cleanup."""
    mem.pin_memory(
        content=request.content,
        context=request.context,
        tags=request.tags,
    )
    return {
        "success": True,
        "message": f"Memory pinned: '{request.content[:50]}...'",
    }


# ─── Learning Concepts ───────────────────────────────────────────

@router.get("/concepts")
async def get_concepts(
    days: int = Query(30, ge=1, le=365, description="Days to look back"),
    mem: Memory = Depends(get_memory),
):
    """Get learning concepts extracted from daily activity summaries."""
    concepts = mem.get_concepts(days=days)
    return {
        "concepts": concepts,
        "total": len(concepts),
        "days": days,
    }