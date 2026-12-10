"""Tests for workspace capture sanitization, breakaway launching, progress restore, and search cache."""
from pathlib import Path
from unittest.mock import patch, MagicMock
from jarvis.actions import sanitize_launch_args, sanitize_launch_cwd, open_application
from jarvis.workspaces import WorkspaceManager
from jarvis.memory import Memory

ROOT = Path(__file__).resolve().parent.parent


def test_sanitize_launch_args_strips_transient_browser_flags():
    """Verify --os-upgraded-session and internal Chromium flags are removed while preserving user args."""
    exe = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    raw = [
        "--os-upgraded-session",
        "--no-startup-window",
        "--type=renderer",
        "--mojo-platform-channel-handle=123",
        "--profile-directory=Profile 1",
        "https://example.com",
    ]
    cleaned = sanitize_launch_args(exe, raw)
    assert cleaned == ["--profile-directory=Profile 1", "https://example.com"]


def test_sanitize_launch_args_string_input():
    exe = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    assert sanitize_launch_args(exe, "--os-upgraded-session") == []
    assert sanitize_launch_args(exe, '--new-window "https://docs.python.org"') == [
        "--new-window",
        "https://docs.python.org",
    ]


def test_sanitize_launch_cwd_rejects_versioned_app_subfolder(tmp_path):
    app_dir = tmp_path / "Edge" / "Application"
    ver_dir = app_dir / "158.0.4370.61"
    ver_dir.mkdir(parents=True)
    exe_path = app_dir / "msedge.exe"
    exe_path.write_text("", encoding="utf-8")

    # Internal versioned subfolder inside exe dir should be rejected
    assert sanitize_launch_cwd(str(exe_path), str(ver_dir)) is None
    # Nonexistent folder should be rejected
    assert sanitize_launch_cwd(str(exe_path), str(tmp_path / "missing")) is None
    # Real user project directory should be preserved
    proj_dir = tmp_path / "my_project"
    proj_dir.mkdir()
    assert sanitize_launch_cwd(str(exe_path), str(proj_dir)) == str(proj_dir)


@patch("jarvis.actions.subprocess.Popen")
def test_restore_workspace_sanitizes_saved_research_snapshot(mock_popen, tmp_path):
    """Simulate the exact saved 'research' workspace from SQLite and confirm --os-upgraded-session is stripped."""
    mock_proc = MagicMock()
    mock_proc.pid = 9999
    mock_proc.poll.return_value = None
    mock_popen.return_value = mock_proc

    db_file = tmp_path / "ws_restore_test.db"
    mem = Memory(db_path=str(db_file))
    wm = WorkspaceManager(memory=mem, seed_defaults=False)

    mem.create_workspace("research", "Captured test")
    mem.add_app_to_workspace(
        workspace_name="research",
        app_name="msedge",
        executable_path="notepad.exe",
        args="--os-upgraded-session",
        cwd=r"C:\Windows\System32",
        state="maximized",
    )
    mem.save_workspace_snapshot("research", {
        "captured_at": "2026-12-09T23:36:18",
        "windows": [{
            "app": "notepad",
            "title": "Untitled - Notepad",
            "exe": "notepad.exe",
            "target": "notepad.exe",
            "args": ["--os-upgraded-session"],
            "cwd": r"C:\Windows\System32",
            "rect": [100, 100, 900, 700],
            "state": "maximized",
        }],
    })

    res = wm.restore_workspace("research", reposition_windows=False)
    assert res["success"] is True
    assert res["apps_launched"] == 1
    assert mock_popen.called
    launched_cmd = mock_popen.call_args[0][0]
    assert "--os-upgraded-session" not in launched_cmd
    assert mock_popen.call_args.kwargs["cwd"] is None


def test_workspace_view_triggers_restore_on_progress_initial_view():
    """Verify WorkspaceView executes handleRestoreWorkspace when opened in progress view from Universal Search."""
    code = (ROOT / "src" / "components" / "WorkspaceView.tsx").read_text(encoding="utf-8")
    assert 'initialView === "progress" && initialWorkspaceName' in code
    assert "handleRestoreWorkspace(initialWorkspaceName)" in code


def test_search_service_uses_get_log_dir():
    """Verify UWP start_apps_cache.json uses writable get_log_dir rather than _internal/logs."""
    code = (ROOT / "omega" / "search" / "service.py").read_text(encoding="utf-8")
    assert "_CACHE_DIR = get_log_dir()" in code


def test_tauri_job_allows_breakaway():
    """Verify Tauri Win32 Job Object sets JOB_OBJECT_LIMIT_BREAKAWAY_OK so restored apps survive Omega exit."""
    code = (ROOT / "src-tauri" / "src" / "main.rs").read_text(encoding="utf-8")
    assert "JOB_OBJECT_LIMIT_BREAKAWAY_OK" in code
    assert "JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK" in code
