"""
Document Analysis API Routes for Omega.

Endpoints:
- POST /omega/document/stream  : SSE streaming for summarization, explanation, and Q&A
- GET  /omega/document/info    : Document inspection and metadata verification
- POST /omega/document/pick    : Native Windows file picker dialog
- GET  /omega/document/recent  : Recently discovered local documents for quick selection
"""

import os
import json
import asyncio
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from omega.document.extractor import DocumentExtractor, DocumentExtractionError
from jarvis.logger import setup_logger

logger = setup_logger("api.routes.document")

router = APIRouter()


class DocumentStreamRequest(BaseModel):
    path: str = Field(min_length=1, description="Absolute path to the local document")
    action: str = Field(default="analyze", description="Action: 'analyze', 'summarize', 'explain', or 'ask'")
    query: str = Field(default="", description="Follow-up question or custom prompt")
    history: Optional[List[Dict[str, str]]] = Field(default=None, description="Prior conversational turns")
    model: Optional[str] = Field(default=None, description="Ollama model override")


@router.post("/stream")
async def stream_document_analysis(req: DocumentStreamRequest):
    """
    Stream document analysis with progress stages (reading, extracting, processing, generating)
    followed by token-by-token generation.
    """
    from omega.document.analyst import DocumentAnalyst
    norm_path = os.path.normpath(req.path)
    if not os.path.exists(norm_path):
        raise HTTPException(status_code=404, detail=f"File not found: '{norm_path}'")

    def event_generator():
        try:
            for event in DocumentAnalyst.stream_analysis(
                file_path=norm_path,
                action=req.action,
                query=req.query,
                history=req.history,
                model=req.model
            ):
                payload = json.dumps(event)
                yield f"data: {payload}\n\n"
        except Exception as e:
            logger.error(f"Error in document streaming generator: {e}")
            err_payload = json.dumps({"type": "error", "error": str(e)})
            yield f"data: {err_payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


@router.get("/info")
async def get_document_info(path: str = Query(..., description="Absolute path to the document")):
    """
    Inspect a document and return metadata, page count, and readability status.
    """
    norm_path = os.path.normpath(path)
    if not os.path.exists(norm_path):
        raise HTTPException(status_code=404, detail=f"File not found: '{norm_path}'")

    try:
        data = DocumentExtractor.extract(norm_path)
        return {
            "path": data["path"],
            "name": data["name"],
            "ext": data["ext"],
            "size_bytes": data["size_bytes"],
            "mtime": data["mtime"],
            "total_pages": data["total_pages"],
            "char_count": data["char_count"],
            "word_count": data["word_count"],
            "is_scanned": data["is_scanned"],
            "is_encrypted": data["is_encrypted"],
            "can_extract": data.get("error") is None,
            "error": data.get("error")
        }
    except DocumentExtractionError as e:
        return {
            "path": norm_path,
            "name": os.path.basename(norm_path),
            "ext": os.path.splitext(norm_path)[1].lower(),
            "can_extract": False,
            "error": str(e)
        }
    except Exception as e:
        logger.error(f"Error reading document info for '{norm_path}': {e}")
        raise HTTPException(status_code=500, detail=f"Failed to inspect document: {str(e)}")


@router.post("/pick")
async def pick_native_file():
    """
    Open native Windows file picker dialog to let the user select a document.
    Runs asynchronously in an executor so the FastAPI event loop is never blocked.
    """
    loop = asyncio.get_event_loop()

    def _open_dialog():
        selected_path = ""
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            selected_path = filedialog.askopenfilename(
                title="Select a Document to Analyze — Omega AI",
                filetypes=[
                    ("Supported Documents (*.pdf, *.docx, *.pptx, *.txt, *.md)", "*.pdf;*.docx;*.pptx;*.txt;*.md;*.markdown;*.py;*.json"),
                    ("PDF Documents (*.pdf)", "*.pdf"),
                    ("Word Documents (*.docx)", "*.docx"),
                    ("PowerPoint Presentations (*.pptx)", "*.pptx"),
                    ("Text & Markdown (*.txt, *.md)", "*.txt;*.md;*.markdown"),
                    ("All Files (*.*)", "*.*")
                ]
            )
            root.destroy()
            if selected_path:
                return selected_path
        except Exception as e:
            logger.debug(f"Tkinter file picker unavailable, trying Win32 dialog: {e}")

        if os.name == "nt":
            try:
                import ctypes
                from ctypes import wintypes

                class OPENFILENAMEW(ctypes.Structure):
                    _fields_ = [
                        ("lStructSize", wintypes.DWORD),
                        ("hwndOwner", wintypes.HWND),
                        ("hInstance", wintypes.HINSTANCE),
                        ("lpstrFilter", wintypes.LPCWSTR),
                        ("lpstrCustomFilter", wintypes.LPWSTR),
                        ("nMaxCustFilter", wintypes.DWORD),
                        ("nFilterIndex", wintypes.DWORD),
                        ("lpstrFile", wintypes.LPWSTR),
                        ("nMaxFile", wintypes.DWORD),
                        ("lpstrFileTitle", wintypes.LPWSTR),
                        ("nMaxFileTitle", wintypes.DWORD),
                        ("lpstrInitialDir", wintypes.LPCWSTR),
                        ("lpstrTitle", wintypes.LPCWSTR),
                        ("Flags", wintypes.DWORD),
                        ("nFileOffset", wintypes.WORD),
                        ("nFileExtension", wintypes.WORD),
                        ("lpstrDefExt", wintypes.LPCWSTR),
                        ("lCustData", wintypes.LPARAM),
                        ("lpfnHook", wintypes.LPVOID),
                        ("lpTemplateName", wintypes.LPCWSTR),
                        ("pvReserved", wintypes.LPVOID),
                        ("dwReserved", wintypes.DWORD),
                        ("FlagsEx", wintypes.DWORD),
                    ]

                buf = ctypes.create_unicode_buffer(1024)
                filt = (
                    "Supported Documents (*.pdf;*.docx;*.pptx;*.txt;*.md)\0"
                    "*.pdf;*.docx;*.pptx;*.txt;*.md;*.markdown;*.py;*.json\0"
                    "All Files (*.*)\0*.*\0\0"
                )
                ofn = OPENFILENAMEW()
                ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
                ofn.lpstrFilter = filt
                ofn.nFilterIndex = 1
                ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
                ofn.nMaxFile = 1024
                ofn.lpstrTitle = "Select a Document to Analyze"
                ofn.Flags = 0x00001000 | 0x00000800 | 0x00000008  # FILEMUSTEXIST | PATHMUSTEXIST | NOCHANGEDIR
                if ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
                    selected_path = buf.value
            except Exception as e:
                logger.warning(f"Win32 file picker failed: {e}")

        return selected_path

    path = await loop.run_in_executor(None, _open_dialog)
    if not path or not os.path.exists(path):
        return {"cancelled": True, "path": "", "name": ""}

    norm_path = os.path.normpath(path)
    stat = os.stat(norm_path)
    return {
        "cancelled": False,
        "path": norm_path,
        "name": os.path.basename(norm_path),
        "ext": os.path.splitext(norm_path)[1].lower(),
        "size_bytes": stat.st_size
    }


@router.get("/recent")
async def get_recent_documents(limit: int = 10):
    """
    Return recent document files from Documents, Downloads, Desktop, and workspace.
    """
    dirs = [
        os.path.normpath(os.path.expanduser("~/Documents")),
        os.path.normpath(os.path.expanduser("~/Downloads")),
        os.path.normpath(os.path.expanduser("~/Desktop")),
        os.path.normpath(os.getcwd())
    ]
    supported_exts = {".pdf", ".docx", ".pptx", ".txt", ".md", ".markdown"}
    results = []
    seen = set()

    for d in dirs:
        if not os.path.isdir(d):
            continue
        try:
            for root, _, files in os.walk(d):
                for f in files:
                    ext = os.path.splitext(f)[1].lower()
                    if ext in supported_exts and not f.startswith("~$") and not f.startswith("."):
                        full_p = os.path.normpath(os.path.join(root, f))
                        if full_p in seen:
                            continue
                        seen.add(full_p)
                        try:
                            st = os.stat(full_p)
                            results.append({
                                "path": full_p,
                                "name": f,
                                "ext": ext,
                                "size_bytes": st.st_size,
                                "mtime": st.st_mtime
                            })
                        except Exception:
                            pass
                # Limit recursion depth to 2
                rel = os.path.relpath(root, d)
                if rel != "." and len(rel.split(os.sep)) >= 2:
                    break
        except Exception as e:
            logger.debug(f"Directory scan skipped ({d}): {e}")

    # Sort by modification time descending
    results.sort(key=lambda x: x["mtime"], reverse=True)
    return {"documents": results[:limit]}
