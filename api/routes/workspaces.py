"""
Workspace API routes for Jarvis Core.

Provides CRUD operations for workspaces plus launch, snapshot,
and restore functionality via the REST API.
"""

from fastapi import APIRouter, Depends, HTTPException
from api.models import (
    WorkspaceCreate, WorkspaceCaptureRequest, WorkspaceEditRequest,
    WorkspaceDuplicateRequest, WorkspaceResponse, LaunchResult
)
from api.dependencies import get_workspace_manager
from jarvis.workspaces import WorkspaceManager

router = APIRouter()


@router.get("/")
def list_workspaces(
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """List all workspaces with their apps and snapshot summaries."""
    workspaces = wm.list_workspaces()
    return {
        "workspaces": workspaces,
        "total": len(workspaces),
    }


@router.get("/desktop-state")
def preview_desktop_state(
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Preview current open application windows and geometry without saving."""
    state = wm.capture_desktop_state()
    return {
        "windows": state,
        "total": len(state),
    }


@router.post("/capture", status_code=201)
def capture_current_workspace(
    request: WorkspaceCaptureRequest,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Capture the current desktop state and save directly as a named workspace."""
    result = wm.capture_workspace(
        name=request.name,
        description=request.description,
        windows=request.windows,
        overwrite=request.overwrite,
    )
    if not result.get("success"):
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Failed to capture workspace."),
        )
    return result


@router.post("/{name}/duplicate", status_code=201)
def duplicate_workspace(
    name: str,
    request: WorkspaceDuplicateRequest,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Duplicate an existing workspace under a new name."""
    result = wm.duplicate_workspace(name=name, new_name=request.new_name)
    if not result.get("success"):
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Failed to duplicate workspace."),
        )
    return result


@router.post("/", status_code=201)
def create_workspace(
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


@router.get("/{name}")
def get_workspace(
    name: str,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Get full details, apps, and snapshot for a single workspace."""
    details = wm.get_workspace_details(name)
    if not details:
        raise HTTPException(
            status_code=404,
            detail=f"Workspace '{name}' not found.",
        )
    return details


@router.put("/{name}")
def edit_workspace(
    name: str,
    request: WorkspaceEditRequest,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Update workspace name, description, category, or applications."""
    result = wm.edit_workspace(
        name=name,
        new_name=request.new_name,
        description=request.description,
        category=request.category,
        apps=request.apps,
    )
    if not result.get("success"):
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Failed to update workspace."),
        )
    return result


@router.delete("/{name}")
def delete_workspace(
    name: str,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Delete a workspace and cascade-remove its associated apps and snapshots."""
    result = wm.delete_workspace(name)

    if not result.get("success"):
        raise HTTPException(
            status_code=404,
            detail=result.get("error", "Workspace not found."),
        )

    return result


@router.post("/{name}/launch")
def launch_workspace(
    name: str,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Launch all applications in a workspace."""
    result = wm.launch_workspace(name, delay_between_apps=0.05)

    if not result.get("success"):
        err = result.get("error") or result.get("message") or "Failed to launch workspace."
        status = 404 if "not found" in str(err).lower() else 400
        raise HTTPException(status_code=status, detail=err)

    return result


@router.post("/{name}/snapshot")
def capture_snapshot(
    name: str,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Capture current open windows as a snapshot for an existing workspace."""
    result = wm.capture_snapshot(name)

    if not result.get("success"):
        raise HTTPException(
            status_code=500,
            detail=result.get("error", "Failed to capture snapshot."),
        )

    return result


@router.post("/{name}/restore")
def restore_snapshot(
    name: str,
    wm: WorkspaceManager = Depends(get_workspace_manager),
):
    """Restore a workspace from its most recent snapshot with window repositioning."""
    result = wm.restore_workspace(name, reposition_windows=True, delay_between_apps=0.05)

    if not result.get("success"):
        err = result.get("error") or result.get("message") or "Failed to restore workspace."
        status = 404 if "not found" in str(err).lower() else 400
        raise HTTPException(status_code=status, detail=err)

    return result
