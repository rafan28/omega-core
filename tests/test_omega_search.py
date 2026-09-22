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

    def test_no_results_falls_back_to_ai(self, tmp_path):
        s = _svc(tmp_path)
        self._index(s)
        results = s.search("zzqqxx123")
        assert results[0]["type"] == "ai"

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
