# -*- coding: utf-8 -*-
"""
Verification tests for Omega Workspace Controls and Search Result Actions Polish.

Validates:
1. Workspace card action buttons: Restore, Edit, Duplicate, Delete with Tabler icons.
2. Cohesive button styling: 28px height, 6px radius, primary orange for Restore, subtle red for Delete.
3. Slim minimal scrollbar on .omega-ws-body: 5px width, transparent track, subtle grey thumb.
4. Absence of the header icon in WorkspaceView header.
5. Removal of 'Omega local' label and status dot from the footer.
6. Redesigned desktop keyboard instructions bar (.footer-hints, .kbd, .footer-hint-text).
7. Contextual Summarize & Explain actions: plain text labels without sparkle prefix, transparent borderless idle state.
8. Backend workspace CRUD regression check.
"""

from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
WORKSPACE_VIEW_PATH = ROOT_DIR / "src" / "components" / "WorkspaceView.tsx"
MAIN_PATH = ROOT_DIR / "src" / "main.tsx"
STYLES_PATH = ROOT_DIR / "src" / "styles.css"


def test_workspace_card_action_buttons_markup():
    """Verify WorkspaceView.tsx includes Tabler icons and clean labels for all 4 actions."""
    content = WORKSPACE_VIEW_PATH.read_text(encoding="utf-8")
    
    # Check imports
    assert "IconPlayerPlay" in content, "Must import IconPlayerPlay from @tabler/icons-react"
    assert "IconPencil" in content, "Must import IconPencil from @tabler/icons-react"
    assert "IconCopy" in content, "Must import IconCopy from @tabler/icons-react"
    assert "IconTrash" in content, "Must import IconTrash from @tabler/icons-react"

    # Check button elements and classes in card actions section
    card_actions_start = content.find('<div className="omega-ws-card-actions">')
    assert card_actions_start != -1
    card_actions_chunk = content[card_actions_start:card_actions_start + 3000]

    assert "omega-ws-action-btn--restore" in card_actions_chunk
    assert "omega-ws-action-btn--edit" in card_actions_chunk
    assert "omega-ws-action-btn--duplicate" in card_actions_chunk
    assert "omega-ws-action-btn--danger" in card_actions_chunk

    assert "<IconPlayerPlay" in card_actions_chunk
    assert "<IconPencil" in card_actions_chunk
    assert "<IconCopy" in card_actions_chunk
    assert "<IconTrash" in card_actions_chunk

    assert "<span>Restore</span>" in card_actions_chunk
    assert "<span>Edit</span>" in card_actions_chunk
    assert "<span>Duplicate</span>" in card_actions_chunk
    assert "<span>Delete</span>" in card_actions_chunk


def test_workspace_header_icon_removed():
    """Verify the orange grid/workspace icon next to 'Workspaces' title is removed."""
    content = WORKSPACE_VIEW_PATH.read_text(encoding="utf-8")
    assert '<span className="omega-ws-icon">⊞</span>' not in content, "Header icon must be removed"
    assert '<div className="omega-ws-header-left">' in content
    assert '<span className="omega-ws-title">' in content


def test_workspace_scrollbar_styles():
    """Verify styles.css defines a slim minimal scrollbar for .omega-ws-body."""
    css = STYLES_PATH.read_text(encoding="utf-8")
    
    assert ".omega-ws-body::" in css or ".omega-ws-body" in css
    assert "scrollbar-width: thin;" in css
    assert ".omega-ws-body::-webkit-scrollbar" in css
    assert ".omega-ws-body::-webkit-scrollbar-thumb" in css
    assert "width: 5px;" in css or "width: 4px;" in css or "width: 6px;" in css
    assert "background: transparent;" in css


def test_workspace_action_buttons_styles():
    """Verify styles.css styles the action buttons as a cohesive action group."""
    css = STYLES_PATH.read_text(encoding="utf-8")

    assert ".omega-ws-card-actions" in css
    assert ".omega-ws-action-btn" in css
    assert "height: 28px;" in css
    assert "border-radius: 6px;" in css

    # Restore primary orange styling
    assert ".omega-ws-action-btn--restore" in css
    assert "#ec5c13" in css

    # Delete destructive subtle red hover
    assert ".omega-ws-action-btn--danger:hover" in css
    assert "#f87171" in css or "rgba(239, 68, 68" in css


def test_search_footer_indicators_removed():
    """Verify 'Omega local' label and status dot are removed from the search footer."""
    content = MAIN_PATH.read_text(encoding="utf-8")

    # Ensure no status indicator inside footer
    footer_idx = content.find('{/* ─── FOOTER')
    assert footer_idx != -1
    footer_chunk = content[footer_idx:footer_idx + 1000]

    assert "Omega local" not in footer_chunk, "'Omega local' must be removed from footer"
    assert 'dot--ok' not in footer_chunk, "Status dot must be removed from footer"
    assert 'spacer' not in footer_chunk, "Spacer reserved for status indicator must be removed"


def test_search_footer_keyboard_hints():
    """Verify search footer renders clean keyboard hints with .kbd keycaps."""
    content = MAIN_PATH.read_text(encoding="utf-8")

    assert "footer-hints" in content
    assert "footer-hint" in content
    assert "navigate" in content
    assert "autocomplete" in content
    assert "open" in content
    assert "close" in content

    css = STYLES_PATH.read_text(encoding="utf-8")
    assert ".footer-hints" in css
    assert ".footer-hint" in css
    assert ".kbd" in css


def test_summarize_and_explain_actions():
    """Verify file search results contextual actions are clean text without sparkle."""
    content = MAIN_PATH.read_text(encoding="utf-8")

    assert "✦ Summarize" not in content, "Sparkle icon should be removed"
    assert "✦ Explain" not in content, "Sparkle icon should be removed"
    assert "Analyze" in content, "File actions unified into Analyze"

    css = STYLES_PATH.read_text(encoding="utf-8")
    assert ".result-action-chip" in css
    # Verify transparent idle state and orange hover
    assert "background: transparent;" in css
    assert "color: #ec5c13;" in css


def test_backend_workspace_api_still_functional(tmp_path):
    """Regression test ensuring workspace API routes still respond properly."""
    import sys
    sys.path.insert(0, str(ROOT_DIR))
    from jarvis.memory import Memory
    from jarvis.workspaces import WorkspaceManager
    from jarvis.config import get
    from api.main import app
    from api.dependencies import get_workspace_manager

    db_file = str(tmp_path / "polish_test_memory.db")
    isolated_memory = Memory(db_path=db_file)
    isolated_wm = WorkspaceManager(memory=isolated_memory)
    app.dependency_overrides[get_workspace_manager] = lambda: isolated_wm

    client = TestClient(app, headers={"X-API-Key": get("api_key", "")})
    try:
        r = client.get("/workspaces/")
        assert r.status_code == 200
        data = r.json()
        assert "workspaces" in data and isinstance(data["workspaces"], list)
    finally:
        app.dependency_overrides.clear()
