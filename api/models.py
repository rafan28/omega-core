from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime

# ─── Request Models ───────────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, description="The user's message to Jarvis")
    use_context: bool = Field(True, description="Whether to inject activity context")
    stream: bool = Field(False, description="Whether to stream the response")

class EmbedRequest(BaseModel):
    limit: int = Field(100, ge=1, le=1000, description="Max entries to embed")

class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Search query")
    top_k: int = Field(5, ge=1, le=20, description="Number of results to return")

class SummarizeRequest(BaseModel):
    date: Optional[str] = Field(None, description="Date to summarize (YYYY-MM-DD). Defaults to today.")

# ─── Response Models ──────────────────────────────────────────────

class ChatResponse(BaseModel):
    reply: str
    context_used: bool
    token_estimate: int

class ActivityEntry(BaseModel):
    id: int
    timestamp: str
    app_name: str
    window_title: Optional[str]
    project: Optional[str]
    duration_sec: int

class SearchResult(BaseModel):
    score: float
    text: str
    activity_id: str

class ProjectInfo(BaseModel):
    name: str
    total_seconds: int
    last_active: str
    first_seen: str

class MemoryStats(BaseModel):
    total_entries: int
    total_seconds: Optional[int]
    unique_apps: Optional[int]
    unique_projects: Optional[int]

class SummarizeResponse(BaseModel):
    date: str
    summary: str
    already_existed: bool

class StatusResponse(BaseModel):
    status: str
    current_app: Optional[str]
    current_title: Optional[str]
    current_project: Optional[str]
    seconds_on_window: Optional[int]
    tracker_running: bool
    index_size: int