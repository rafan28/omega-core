"""
Action API routes for Jarvis Core.

Exposes system actions (open apps, files, URLs) and the natural
language action dispatcher via the REST API.
"""

from fastapi import APIRouter, Depends, HTTPException
from api.models import (
    OpenAppRequest, OpenFileRequest, OpenUrlRequest, DispatchRequest,
)
from api.dependencies import get_dispatcher
from jarvis.actions import (
    open_application, open_file, open_url, get_system_info, get_open_windows,
)

router = APIRouter()


@router.post("/open-app")
async def api_open_app(request: OpenAppRequest):
    """Open an application by name or path."""
    result = open_application(request.app_name, args=request.args)
    if not result.get("success"):
        raise HTTPException(
            status_code=500,
            detail=result.get("error", "Failed to open application."),
        )
    return result


@router.post("/open-file")
async def api_open_file(request: OpenFileRequest):
    """Open a file with its default application."""
    result = open_file(request.file_path)
    if not result.get("success"):
        raise HTTPException(
            status_code=500,
            detail=result.get("error", "Failed to open file."),
        )
    return result


@router.post("/open-url")
async def api_open_url(request: OpenUrlRequest):
    """Open a URL in the default or specified browser."""
    result = open_url(request.url, browser=request.browser)
    if not result.get("success"):
        raise HTTPException(
            status_code=500,
            detail=result.get("error", "Failed to open URL."),
        )
    return result


@router.get("/system-info")
async def api_system_info():
    """Get current system resource usage (CPU, RAM, disk, top processes)."""
    result = get_system_info()
    if not result.get("success"):
        raise HTTPException(
            status_code=500,
            detail=result.get("error", "Failed to get system info."),
        )
    return result


@router.get("/open-windows")
async def api_open_windows():
    """List all currently open windows with process info."""
    try:
        windows = get_open_windows()
        return {
            "windows": windows,
            "total": len(windows),
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to list windows: {str(e)}",
        )


@router.post("/dispatch")
async def api_dispatch(request: DispatchRequest):
    """
    Natural language action dispatch.

    Classifies the message intent via LLM and routes to the appropriate
    action handler. Returns the action result and context.
    """
    from api.dependencies import get_dispatcher

    # Import dispatcher from main to get the shared instance
    from api.main import dispatcher

    if not dispatcher:
        raise HTTPException(
            status_code=503,
            detail="Dispatcher not initialized.",
        )

    result = dispatcher.dispatch(request.message)
    return result
