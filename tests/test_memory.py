import pytest
import os
import tempfile
import sqlite3
from jarvis.memory import Memory

@pytest.fixture
def memory():
    """Create a Memory instance using a temporary database for each test."""
    # Use a temp file so tests don't touch the real database
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name
    
    mem = Memory()
    mem.db_path = temp_db
    mem._init_db()
    
    yield mem
    
    # Cleanup after test
    os.unlink(temp_db)

def test_log_activity(memory):
    """Logging an activity should add one row."""
    memory.log_activity("VS Code", "chat.py", "jarvis-core", 120)
    rows = memory.get_recent_activity(10)
    assert len(rows) == 1
    assert rows[0]["app_name"] == "VS Code"

def test_get_recent_activity_limit(memory):
    """get_recent_activity should respect the limit."""
    for i in range(5):
        memory.log_activity("App", f"Window {i}", "project", 10)
    rows = memory.get_recent_activity(3)
    assert len(rows) == 3

def test_get_active_projects(memory):
    """Active projects should return distinct projects."""
    memory.log_activity("VS Code", "file.py", "jarvis-core", 100)
    memory.log_activity("VS Code", "file2.py", "jarvis-core", 100)
    memory.log_activity("Chrome", "docs", "other-project", 50)
    projects = memory.get_active_projects()
    project_names = [p["project"] for p in projects]
    assert "jarvis-core" in project_names
    assert "other-project" in project_names

def test_save_and_get_session_summary(memory):
    """Saving and retrieving a summary should round-trip correctly."""
    memory.save_session_summary("2025-01-15", "Worked on memory system", 3600)
    result = memory.get_session_summary("2025-01-15")
    assert result is not None
    assert result["summary"] == "Worked on memory system"
    assert result["total_time"] == 3600