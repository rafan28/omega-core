"""Verification tests for Workspace panel temporary lifecycle and UI performance contract."""
from pathlib import Path
import pytest
from jarvis.workspaces import WorkspaceManager

ROOT = Path(__file__).resolve().parent.parent
MAIN_TSX = ROOT / "src" / "main.tsx"
STYLES_CSS = ROOT / "src" / "styles.css"


def test_mode_changed_clears_workspace_view():
    """Verify that mode-changed listener resets workspaceViewConfig on launcher, web, ai, and hidden."""
    code = MAIN_TSX.read_text(encoding="utf-8")
    assert 'listen<string>("mode-changed"' in code
    idx = code.find('listen<string>("mode-changed"')
    block = code[idx:idx + 2200]
    assert 'setWorkspaceViewConfig(null)' in block
    assert block.count('setWorkspaceViewConfig(null)') >= 4, (
        "workspaceViewConfig must be cleared on launcher, web, ai, and hidden"
    )


def test_hide_function_clears_workspace_view():
    """Verify that hide() dismisses the workspace panel."""
    code = MAIN_TSX.read_text(encoding="utf-8")
    idx = code.find("const hide = useCallback(")
    block = code[idx:idx + 350]
    assert "setWorkspaceViewConfig(null);" in block


def test_on_query_change_clears_workspace_view():
    """Verify that onQueryChange dismisses the workspace panel so new search results are not blocked."""
    code = MAIN_TSX.read_text(encoding="utf-8")
    idx = code.find("const onQueryChange = (text: string) => {")
    block = code[idx:idx + 400]
    assert "setWorkspaceViewConfig" in block
    assert "null" in block


def test_clear_button_clears_workspace_view():
    """Verify that the clear query button clears the workspace panel."""
    code = MAIN_TSX.read_text(encoding="utf-8")
    idx = code.find('className="omega-clear-btn"')
    block = code[idx:idx + 400]
    assert "setWorkspaceViewConfig(null)" in block


def test_handle_enter_workspace_fast_paths():
    """Verify that handleEnter fast-paths open the workspace panel instead of silently hiding."""
    code = MAIN_TSX.read_text(encoding="utf-8")
    idx = code.find("const listMatch =")
    block = code[idx:idx + 400]
    assert 'setWorkspaceViewConfig({ isOpen: true, view: "list" })' in block


def test_window_resize_effect_does_not_depend_on_search_results_length():
    """Verify resize effect does NOT re-run on every keystroke/result length change to prevent UI stutter."""
    code = MAIN_TSX.read_text(encoding="utf-8")
    start = code.find("// Dynamically update Tauri window height")
    end = code.find("}, [", start)
    dep_end = code.find("]);", end)
    effect_block = code[start:dep_end + 3]
    # The dependency array must not contain launcherResults.length or webSuggestions.length
    assert "launcherResults.length" not in effect_block
    assert "webSuggestions.length" not in effect_block
    assert "[mode, hasExpandedContent, workspaceViewConfig?.isOpen]" in effect_block


def test_stage_layout_anchoring():
    """Verify that .stage is top-anchored with align-items: flex-start and transparent shadow padding."""
    css = STYLES_CSS.read_text(encoding="utf-8")
    idx = css.find(".stage {")
    block = css[idx:idx + 300]
    assert "align-items: flex-start;" in block
    assert "padding: 12px 28px 32px 28px;" in block


def test_persistent_paths_isolation(tmp_path, monkeypatch):
    """Verify jarvis.paths honors OMEGA_DATA_DIR and OMEGA_LOG_DIR without mutating repo files."""
    from jarvis import paths
    data_dir = tmp_path / "omega_data"
    log_dir = tmp_path / "omega_logs"
    monkeypatch.setenv("OMEGA_DATA_DIR", str(data_dir))
    monkeypatch.setenv("OMEGA_LOG_DIR", str(log_dir))
    assert paths.get_data_dir() == str(data_dir)
    assert paths.get_log_dir() == str(log_dir)
    assert data_dir.exists()
    assert log_dir.exists()


def test_ollama_status_helper_returns_structured_fields():
    """Verify Ollama availability detector always returns status, message, and instructions."""
    from omega.ai.ollama_status import check_ollama_status
    st = check_ollama_status(timeout=0.3)
    assert st["status"] in ("ready", "not_installed", "not_running", "model_missing")
    assert "model" in st
    assert "message" in st
    assert "instructions" in st


def test_workspace_manager_backend_data_preserved(tmp_path):
    """Verify persistent SQLite workspace operations remain completely intact."""
    from jarvis.memory import Memory
    db_file = tmp_path / "test_lifecycle_ws.db"
    mem = Memory(db_path=str(db_file))
    wm = WorkspaceManager(memory=mem)

    test_name = "Lifecycle_Test_WS"
    wm.create_workspace(
        name=test_name,
        description="Lifecycle verification workspace",
        category="Test",
        apps=[{"name": "Notepad", "executable": "notepad.exe"}]
    )

    ws = wm.get_workspace_details(test_name)
    assert ws is not None
    assert ws["name"] == test_name

    dup_name = f"{test_name}_dup"
    wm.duplicate_workspace(test_name, dup_name)
    dup = wm.get_workspace_details(dup_name)
    assert dup is not None
    assert dup["name"] == dup_name
    wm.delete_workspace(dup_name)

