import pytest
import tempfile
import os
from jarvis.projects import ProjectManager

@pytest.fixture
def project_manager():
    pm = ProjectManager()
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name
    pm.memory.db_path = temp_db
    pm.memory._init_db()
    yield pm
    os.unlink(temp_db)

def test_extract_filename_vscode(project_manager):
    """Should extract filename from VS Code title."""
    result = project_manager._extract_filename("chat.py - jarvis-core - Visual Studio Code")
    assert result == "chat.py"

def test_extract_filename_unsaved(project_manager):
    """Should handle unsaved indicator bullet."""
    result = project_manager._extract_filename("● memory.py - jarvis-core - Visual Studio Code")
    assert result == "memory.py"

def test_extract_filename_none(project_manager):
    """Should return None for None input."""
    result = project_manager._extract_filename(None)
    assert result is None

def test_extract_filename_no_extension(project_manager):
    """Should return None for titles without file extensions."""
    result = project_manager._extract_filename("jarvis-core - Visual Studio Code")
    assert result is None

def test_process_activity_creates_project(project_manager):
    """Processing activity should create a project record."""
    project_manager.process_activity("Code", "chat.py - jarvis-core - Visual Studio Code", "jarvis-core", 120)
    project = project_manager.memory.get_project("jarvis-core")
    assert project is not None
    assert project["name"] == "jarvis-core"
    assert project["total_seconds"] == 120

def test_process_activity_no_project(project_manager):
    """Processing activity with no project should not crash."""
    project_manager.process_activity("Chrome", "Google", None, 60)
    projects = project_manager.memory.get_all_projects()
    assert len(projects) == 0

def test_list_projects_empty(project_manager):
    """Should return message when no projects tracked."""
    result = project_manager.list_projects()
    assert "No projects" in result

def test_get_project_summary_unknown(project_manager):
    """Should return not found message for unknown project."""
    result = project_manager.get_project_summary("nonexistent")
    assert "No project" in result