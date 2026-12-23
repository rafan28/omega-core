"""Tests for the Omega search scoring and history recording."""

import os

from omega.search.service import SearchService
from omega.history import ActionHistory


def _svc(tmp_path):
    """SearchService without background indexing (we inject items directly)."""
    h = ActionHistory(db_path=str(tmp_path / "h.db"))
    s = SearchService.__new__(SearchService)
    s.api_url = "http://127.0.0.1:1"
    s.api_key = ""
    s.history = h
    s.items = []
    s.built_in_apps = []
    s.installed_apps = []
    s.system_commands = []
    s.recent_files = []
    s.workspace_items = []
    return s


class TestScoring:
    def _index(self, s):
        s.items = [
            {"id": "app_vscode", "title": "Visual Studio Code", "type": "app",
             "path": "c:/x/Code.exe", "command": "", "sub": "Application",
             "keywords": ["vscode", "vs code", "vsc", "code"]},
            {"id": "app_wt", "title": "Windows Terminal", "type": "app",
             "path": "c:/x/wt.exe", "command": "", "sub": "Application",
             "keywords": ["terminal", "wt"]},
            {"id": "file_report", "title": "report.pdf", "type": "file",
             "path": "c:/x/report.pdf", "command": "", "sub": "File",
             "keywords": ["report.pdf", "report"]},
            {"id": "cmd_bt", "title": "Bluetooth Settings", "type": "settings",
             "path": "", "command": "ms-settings:bluetooth", "sub": "Command",
             "keywords": ["bluetooth"]},
        ]

    def test_exact_title_wins(self, tmp_path):
        s = _svc(tmp_path)
        self._index(s)
        results = s.search("visual studio code")
        assert results[0]["id"] == "app_vscode"

    def test_alias_match(self, tmp_path):
        s = _svc(tmp_path)
        self._index(s)
        results = s.search("vscode")
        assert results[0]["id"] == "app_vscode"

    def test_acronym_match(self, tmp_path):
        s = _svc(tmp_path)
        self._index(s)
        results = s.search("vsc")
        assert results[0]["id"] == "app_vscode"

    def test_typo_fuzzy(self, tmp_path):
        s = _svc(tmp_path)
        self._index(s)
        results = s.search("termianl")  # typo
        assert results and results[0]["id"] == "app_wt"

    def test_no_results_returns_empty(self, tmp_path):
        s = _svc(tmp_path)
        self._index(s)
        results = s.search("zzqqxx123")
        assert results == []

    def test_category_filter(self, tmp_path):
        s = _svc(tmp_path)
        self._index(s)
        results = s.search("", active_cat="app")
        assert all(r["type"] == "app" for r in results)

    def test_usage_boost(self, tmp_path):
        s = _svc(tmp_path)
        self._index(s)
        # Usage-record terminal several times
        for _ in range(10):
            s.history.record_usage("app_wt", "Windows Terminal")
        import time
        time.sleep(0.3)  # allow writer thread to flush
        # Query where both match equally by prefix
        s2_items = s.items + [
            {"id": "app_w2", "title": "Windows Whatever", "type": "app",
             "path": "", "command": "", "sub": "Application", "keywords": []}
        ]
        s.items = s2_items
        results = s.search("windows")
        assert results[0]["id"] == "app_wt"


class TestWorkspaceSynthesis:
    def test_save_workspace_synthesizes_action(self, tmp_path):
        s = _svc(tmp_path)
        results = s.search("save workspace as my_desk")
        assert len(results) > 0
        top = results[0]
        assert top["type"] == "workspace"
        assert top["command"] == "__save_workspace__:my_desk"
        assert "my_desk" in top["title"]

    def test_save_state_synthesizes_action(self, tmp_path):
        s = _svc(tmp_path)
        results = s.search("save state as my_desk")
        assert len(results) > 0
        top = results[0]
        assert top["type"] == "workspace"
        assert top["command"] == "__save_workspace__:my_desk"

    def test_list_workspaces_synthesizes_action(self, tmp_path):
        s = _svc(tmp_path)
        results = s.search("list workspaces")
        assert len(results) > 0
        top = results[0]
        assert top["type"] == "workspace"
        assert top["command"] == "__list_workspaces__"

    def test_restore_workspace_synthesizes_action(self, tmp_path):
        s = _svc(tmp_path)
        results = s.search("restore my_desk workspace")
        assert len(results) > 0
        top = results[0]
        assert top["type"] == "workspace"
        assert top["command"] == "__restore__:my_desk"

    def test_delete_workspace_synthesizes_action(self, tmp_path):
        s = _svc(tmp_path)
        results = s.search("delete workspace my_desk")
        assert len(results) > 0
        top = results[0]
        assert top["type"] == "workspace"
        assert top["command"] == "__delete_workspace__:my_desk"

    def test_launch_item_workspace_actions(self, tmp_path):
        from omega.service import OmegaService
        svc = OmegaService(api_key="test")
        # List workspaces
        res = svc.launch_item({
            "id": "ws_cmd_list",
            "title": "List Workspaces",
            "type": "workspace",
            "command": "__list_workspaces__",
        })
        assert res.get("kind") == "done"
        assert res.get("success") is True
        assert "workspaces" in res


class TestHistory:
    def test_record_and_read(self, tmp_path):
        h = ActionHistory(db_path=str(tmp_path / "h.db"))
        h.record(query="open vscode", intent="open_apps",
                 tool="open_application", args={"app_name": "code"},
                 status="executed", verification={"verified": True})
        h._queue.join()
        rows = h.get_recent()
        assert rows[0]["tool"] == "open_application"
        assert rows[0]["query"] == "open vscode"
        h.close()

    def test_undo_rename(self, tmp_path):
        from omega.computer.files import rename_path
        h = ActionHistory(db_path=str(tmp_path / "h.db"))
        base = tmp_path / "f.txt"
        base.write_text("hi")
        res = rename_path(str(base), "g.txt")
        assert res["success"]
        h.record(tool="rename_path", args={}, status="executed",
                 reversible=True, undo_data=res["undo_data"])
        h._queue.join()
        entry = h.get_recent()[0]
        assert not os.path.exists(str(base))
        assert os.path.exists(str(tmp_path / "g.txt"))
        undo_res = h.undo(entry["id"])
        assert undo_res["success"]
        assert os.path.exists(str(base))
        h.close()


def test_uwp_scan_suppresses_console_window(tmp_path, monkeypatch):
    """Ensure UWP StartApps scan passes CREATE_NO_WINDOW and SW_HIDE on Windows."""
    import subprocess
    from unittest.mock import MagicMock
    import omega.search.service as svc_mod

    cache_file = tmp_path / "start_apps_cache.json"
    monkeypatch.setattr(svc_mod, "_START_APPS_CACHE", str(cache_file))

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        m = MagicMock()
        m.stdout = '[{"Name": "Calculator", "AppID": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"}]'
        return m

    monkeypatch.setattr(svc_mod.subprocess, "run", fake_run)

    s = _svc(tmp_path)
    s._scan_uwp_apps()

    assert captured["cmd"][0] == "powershell"
    assert "-WindowStyle" in captured["cmd"] and "Hidden" in captured["cmd"]
    if svc_mod.sys.platform == "win32":
        assert captured["kwargs"].get("creationflags", 0) & getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        si = captured["kwargs"].get("startupinfo")
        assert si is not None
        assert si.dwFlags & subprocess.STARTF_USESHOWWINDOW
        assert si.wShowWindow == subprocess.SW_HIDE
    assert len(s.uwp_apps) == 1
    assert cache_file.exists()
