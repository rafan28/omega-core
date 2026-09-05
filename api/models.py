"""
Pydantic request/response models for the Jarvis Core API.

Defines typed schemas for all API endpoints including chat, memory,
workspaces, actions, and dispatch operations.
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime

# ─── Chat Models ──────────────────────────────────────────────────

class ChatRequest(BaseModel):
    """Request body for chat endpoints."""
    message: str = Field(..., min_length=1, description="The user's message to Jarvis")
    use_context: bool = Field(True, description="Whether to inject activity context")
    stream: bool = Field(False, description="Whether to stream the response")

class ChatResponse(BaseModel):
    """Response from non-streaming chat."""
    reply: str
    context_used: bool
    token_estimate: int

# ─── Memory Models ────────────────────────────────────────────────

class EmbedRequest(BaseModel):
    """Request body for embedding activity entries."""
    limit: int = Field(100, ge=1, le=1000, description="Max entries to embed")

class SearchRequest(BaseModel):
    """Request body for semantic search."""
    query: str = Field(..., min_length=1, description="Search query")
    top_k: int = Field(5, ge=1, le=20, description="Number of results to return")

class SummarizeRequest(BaseModel):
    """Request body for daily summary generation."""
    date: Optional[str] = Field(None, description="Date to summarize (YYYY-MM-DD). Defaults to today.")

class PinMemoryRequest(BaseModel):
    """Request body for pinning a memory."""
    content: str = Field(..., min_length=1, description="Memory content to pin")
    context: Optional[str] = Field(None, description="Optional context about when/why")
    tags: Optional[str] = Field(None, description="Optional comma-separated tags")

class ActivityEntry(BaseModel):
    """Schema for a single activity log entry."""
    id: int
    timestamp: str
    app_name: str
    window_title: Optional[str]
    project: Optional[str]
    duration_sec: int

class SearchResult(BaseModel):
    """Schema for a semantic search result."""
    score: float
    text: str
    activity_id: str

class ProjectInfo(BaseModel):
    """Schema for project information."""
    name: str
    total_seconds: int
    last_active: str
    first_seen: str

class MemoryStats(BaseModel):
    """Schema for memory statistics."""
    total_entries: int
    total_seconds: Optional[int]
    unique_apps: Optional[int]
    unique_projects: Optional[int]

class SummarizeResponse(BaseModel):
    """Response from daily summary generation."""
    date: str
    summary: str
    already_existed: bool

class ConceptEntry(BaseModel):
    """Schema for a learning concept."""
    date: str
    concept: str
    context: Optional[str]

class StatusResponse(BaseModel):
    """Full system status response."""
    status: str
    current_app: Optional[str]
    current_title: Optional[str]
    current_project: Optional[str]
    seconds_on_window: Optional[int]
    tracker_running: bool
    index_size: int

# ─── Workspace Models ─────────────────────────────────────────────

class WorkspaceCreate(BaseModel):
    """Request body for creating a workspace."""
    name: str = Field(..., min_length=1, description="Workspace name")
    description: Optional[str] = Field(None, description="Optional description")
    apps: Optional[List[str]] = Field(None, description="List of app names to include")

class WorkspaceResponse(BaseModel):
    """Response schema for workspace details."""
    name: str
    description: Optional[str]
    created_at: str
    last_used: Optional[str]
    use_count: int
    app_count: int
    apps: List[str]

class LaunchResult(BaseModel):
    """Response from launching a workspace."""
    success: bool
    workspace: str
    apps_launched: int

# ─── Action Models ────────────────────────────────────────────────

class OpenAppRequest(BaseModel):
    """Request body for opening an application."""
    app_name: str = Field(..., min_length=1, description="App name or full exe path")
    args: Optional[List[str]] = Field(None, description="Optional command line arguments")

class OpenFileRequest(BaseModel):
    """Request body for opening a file."""
    file_path: str = Field(..., min_length=1, description="Path to file to open")

class OpenUrlRequest(BaseModel):
    """Request body for opening a URL."""
    url: str = Field(..., min_length=1, description="URL to open")
    browser: Optional[str] = Field(None, description="Specific browser to use")

class DispatchRequest(BaseModel):
    """Request body for natural language action dispatch."""
    message: str = Field(..., min_length=1, description="Natural language command")

# ─── Privacy Models ───────────────────────────────────────────────

class ExcludeAppRequest(BaseModel):
    """Request body for excluding an app from tracking."""
    app_name: str = Field(..., min_length=1, description="Application name to exclude")

class AddKeywordRequest(BaseModel):
    """Request body for adding a redaction keyword."""
    keyword: str = Field(..., min_length=1, description="Keyword that triggers title redaction")

# ─── Retention Models ─────────────────────────────────────────────

class CleanupRequest(BaseModel):
    """Request body for memory retention cleanup."""
    dry_run: bool = Field(False, description="If true, report what would be deleted without deleting")