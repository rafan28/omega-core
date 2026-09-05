"""
Workspace API routes for Jarvis Core.

Provides CRUD operations for workspaces plus launch, snapshot,
and restore functionality via the REST API.
"""

from fastapi import APIRouter, Depends, HTTPException
from api.models import WorkspaceCreate, WorkspaceResponse, LaunchResult
from api.dependencies import get_workspace_manager
from jarvis.workspaces import WorkspaceManager

router = APIRouter()


@router.get("/")
async def list_workspaces(
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """List all workspaces with their apps."""
    workspaces = wm.list_workspaces()
    return {
        "workspaces": workspaces,
        "total": len(workspaces),
    }


@router.post("/", status_code=201)
async def create_workspace(
    request: WorkspaceCreate,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Create a new workspace with optional app list."""
    result = wm.create_workspace(
        name=request.name,
        description=request.description,
        apps=request.apps,
    )

    if not result.get("success"):
        raise HTTPException(
            status_code=409,
            detail=result.get("error", "Failed to create workspace."),
        )

    return result


@router.delete("/{name}")
async def delete_workspace(
    name: str,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Delete a workspace and its associated apps."""
    result = wm.delete_workspace(name)

    if not result.get("success"):
        raise HTTPException(
            status_code=404,
            detail=result.get("error", "Workspace not found."),
        )

    return result


@router.post("/{name}/launch")
async def launch_workspace(
    name: str,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Launch all applications in a workspace."""
    result = wm.launch_workspace(name)

    if not result.get("success"):
        raise HTTPException(
            status_code=404,
            detail=result.get("error", "Failed to launch workspace."),
        )

    return result


@router.post("/{name}/snapshot")
async def capture_snapshot(
    name: str,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Capture current open windows as a snapshot for a workspace."""
    result = wm.capture_snapshot(name)

    if not result.get("success"):
        raise HTTPException(
            status_code=500,
            detail=result.get("error", "Failed to capture snapshot."),
        )

    return result


@router.post("/{name}/restore")
async def restore_snapshot(
    name: str,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Restore a workspace from its most recent snapshot."""
    result = wm.restore_from_snapshot(name)

    if not result.get("success"):
        raise HTTPException(
            status_code=404,
            detail=result.get("error", "No snapshot found for this workspace."),
        )

    return result
