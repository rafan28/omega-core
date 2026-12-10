"""
Omega API routes — the unified interface for the Tauri shell.

GET  /search?q=&cat=       ranked desktop search
POST /router               mode classification (search/action/ai/memory)
POST /plan                 build + validate a plan (no execution)
POST /execute              run the plan pipeline (L2 plans need confirm=true)
GET  /history              recent action history
POST /history/{id}/undo    undo a reversible action
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any

from api.dependencies import get_context_builder
from omega.service import get_omega_service
from omega.router import route
from jarvis.logger import setup_logger

logger = setup_logger("api.routes.omega")

router = APIRouter()


def _svc(request: Request):
    api_key = request.headers.get("x-api-key", "")
    return get_omega_service(api_key=api_key)


# ─── Models ──────────────────────────────────────────────────────


class TextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class ExecuteRequest(TextRequest):
    confirmed: bool = False


class LaunchItemRequest(BaseModel):
    id: str = ""
    title: str = ""
    type: str
    path: str = ""
    target: str = ""
    command: str = ""
    sub: str = ""
    uwp: bool = False
    record_only: bool = False


# ─── Routes ──────────────────────────────────────────────────────


@router.get("/ai/status")
async def get_ai_status():
    """Detect whether Ollama is installed, running, and has the configured model."""
    from omega.ai.ollama_status import check_ollama_status
    return check_ollama_status(timeout=1.0)


@router.get("/search")
async def search(q: str = "", cat: str = "all", request: Request = None):
    """Ranked desktop search across apps, files, commands, workspaces."""
    svc = _svc(request)
    try:
        results = svc.search.search(q, active_cat=cat)
        return {"query": q, "results": results, "total": len(results)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search failed: {e}")


@router.get("/suggestions")
async def get_suggestions(q: str = "", limit: int = 6, request: Request = None):
    """
    Real-time autocomplete suggestions for Web Search & Omnibox.
    Dispatches to UnifiedWebSuggestionProvider (browser history + bookmarks + apps + Google suggestions).
    Returns empty list when query is empty.
    """
    clean_q = q.strip()
    if not clean_q:
        return {"query": q, "suggestions": []}

    try:
        from omega.search.suggestions import get_default_suggestion_provider
        provider = get_default_suggestion_provider()
        results = provider.get_suggestions(clean_q, limit=limit)
        return {"query": q, "suggestions": results}
    except Exception as e:
        logger.warning(f"Suggestion retrieval failed: {e}")
        return {"query": q, "suggestions": []}


@router.get("/icon")
async def get_app_icon(path: str = ""):
    """Retrieve raw PNG icon for an executable, shortcut, or shell target."""
    if not path:
        raise HTTPException(status_code=400, detail="Missing path parameter")
    try:
        from omega.computer.icons import get_icon_png_bytes
        png = get_icon_png_bytes(path)
        if not png:
            raise HTTPException(status_code=404, detail="Icon not found")
        from fastapi.responses import Response
        return Response(
            content=png,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=604800"},
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/router")
async def classify(req: TextRequest):
    """Classify the query mode. Deterministic; never blocks on the LLM."""
    m = route(req.text)
    return {"mode": m.value}


@router.post("/plan")
async def plan(req: TextRequest, request: Request):
    """Build + validate a plan without executing it."""
    svc = _svc(request)
    result = svc.plan(req.text)
    if result.get("error"):
        raise HTTPException(status_code=422, detail=result["error"])
    return result


@router.post("/execute")
async def execute(req: ExecuteRequest, request: Request):
    """
    Run the full pipeline: plan -> validate -> (confirm if L2) -> execute.

    If the plan is risk-level 2 and confirmed=false, returns the plan with
    needs_confirmation=true and executes nothing. The overlay shows the
    confirmation card and re-submits with confirmed=true.
    """
    svc = _svc(request)
    plan_info = svc.plan(req.text)
    if plan_info.get("error"):
        raise HTTPException(status_code=422, detail=plan_info["error"])
    if plan_info.get("needs_confirmation") and not req.confirmed:
        return {
            "needs_confirmation": True,
            "risk": plan_info["risk"],
            "plan": plan_info["plan"],
        }
    result = svc.confirm_and_execute(req.text)
    result["needs_confirmation"] = False
    return result


@router.post("/launch")
async def launch(req: LaunchItemRequest, request: Request):
    """
    Execute a search-result item (launcher entry point).
    type 'ai' returns {kind: "ai"} so the UI switches to chat mode.
    """
    svc = _svc(request)
    return svc.launch_item(req.model_dump())


@router.get("/history")
async def history(limit: int = 50, request: Request = None):
    svc = _svc(request)
    return {"history": svc.history_recent(limit=limit)}


@router.post("/history/{entry_id}/undo")
async def undo(entry_id: int, request: Request):
    svc = _svc(request)
    result = svc.undo(entry_id)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Undo failed."))
    return result
