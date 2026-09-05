"""
Retention API routes for Jarvis Core.

Exposes memory retention and cleanup operations — run cleanup,
check retention status — via the REST API.
"""

from fastapi import APIRouter, Depends
from api.models import CleanupRequest
from api.dependencies import get_retention
from jarvis.retention import MemoryRetention

router = APIRouter()


@router.post("/cleanup")
async def run_cleanup(
    request: CleanupRequest,
    retention: MemoryRetention = Depends(get_retention),
):
    """
    Run memory retention cleanup.

    Deletes activity entries older than the configured retention period
    and rebuilds the FAISS index. Use dry_run=True to preview what
    would be deleted without making changes.
    """
    stats = retention.run_cleanup(dry_run=request.dry_run)
    return stats


@router.get("/status")
async def retention_status(
    retention: MemoryRetention = Depends(get_retention),
):
    """Get current retention configuration and status."""
    return {
        "retention_days": retention.retention_days,
        "memory_has_embedder": retention.embedder is not None,
    }
