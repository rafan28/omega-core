"""
Privacy API routes for Jarvis Core.

Exposes privacy settings management — app exclusion lists and
title redaction keywords — via the REST API.
"""

from fastapi import APIRouter, Depends, HTTPException
from api.models import ExcludeAppRequest, AddKeywordRequest
from api.dependencies import get_privacy_manager
from jarvis.privacy import PrivacyManager

router = APIRouter()


@router.get("/settings")
async def get_privacy_settings(
    pm: PrivacyManager = Depends(get_privacy_manager),
):
    """Get current privacy settings (excluded apps and redaction keywords)."""
    return pm.get_settings()


@router.post("/exclude-app")
async def exclude_app(
    request: ExcludeAppRequest,
    pm: PrivacyManager = Depends(get_privacy_manager),
):
    """Add an application to the tracking exclusion list."""
    result = pm.exclude_app(request.app_name)
    if not result["success"]:
        raise HTTPException(status_code=409, detail=result["message"])
    return result


@router.delete("/exclude-app/{app_name}")
async def include_app(
    app_name: str,
    pm: PrivacyManager = Depends(get_privacy_manager),
):
    """Remove an application from the exclusion list (re-enable tracking)."""
    result = pm.include_app(app_name)
    if not result["success"]:
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.post("/keyword")
async def add_keyword(
    request: AddKeywordRequest,
    pm: PrivacyManager = Depends(get_privacy_manager),
):
    """Add a keyword to the title redaction list."""
    result = pm.add_keyword(request.keyword)
    if not result["success"]:
        raise HTTPException(status_code=409, detail=result["message"])
    return result


@router.delete("/keyword/{keyword}")
async def remove_keyword(
    keyword: str,
    pm: PrivacyManager = Depends(get_privacy_manager),
):
    """Remove a keyword from the title redaction list."""
    result = pm.remove_keyword(keyword)
    if not result["success"]:
        raise HTTPException(status_code=404, detail=result["message"])
    return result
