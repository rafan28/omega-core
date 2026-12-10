import json
import os
import sqlite3
import struct
import tempfile
from unittest.mock import patch

import pytest

from jarvis.memory import Memory
from jarvis.workspaces import WorkspaceManager
from omega.computer.browser_tabs import (
    _TitleUrlIndex,
    _parse_snss_navigations,
    clean_uia_tab_title,
    extract_restorable_tab_urls,
    get_restorable_active_tab_position,
    identify_browser,
    normalize_url,
    strip_notification_prefix,
)


def _make_snss_v3_record(tab_id: int, nav_idx: int, url: str, title: str) -> bytes:
    url_b = url.encode("utf-8")
    pad = ((len(url_b) + 3) // 4) * 4 - len(url_b)
    title_b = title.encode("utf-16le")
    inner = (
        struct.pack("<iiI", tab_id, nav_idx, len(url_b))
        + url_b
        + (b"\x00" * pad)
        + struct.pack("<I", len(title))
        + title_b
    )
    payload = bytes([6]) + struct.pack("<I", len(inner)) + inner
    return struct.pack("<H", len(payload)) + payload


class TestBrowserTabHelpers:
    def test_identify_browser(self):
        assert identify_browser(app_name="msedge") == "edge"
        assert identify_browser(exe_path=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe") == "edge"
        assert identify_browser(target="chrome") == "chrome"
        assert identify_browser(app_name="Google Chrome") == "chrome"
        assert identify_browser(app_name="brave.exe") == "brave"
        assert identify_browser(app_name="notepad", exe_path=r"C:\Windows\notepad.exe") is None

    def test_clean_uia_tab_title_suffixes(self):
        assert clean_uia_tab_title("Plan MorphOrb Integration - Memory usage - 395 MB") == "Plan MorphOrb Integration"
        assert clean_uia_tab_title("Group Anagrams - NeetCode - Inactive tab - 233 MB freed up") == "Group Anagrams - NeetCode"
        assert clean_uia_tab_title("YouTube - Audio playing - Memory usage - 120.5 MB") == "YouTube"
        assert clean_uia_tab_title("Spotify - Muted") == "Spotify"

    def test_strip_notification_prefix(self):
        assert strip_notification_prefix("(3333) We Tested Every Celebrity - YouTube") == "We Tested Every Celebrity - YouTube"
        assert strip_notification_prefix("GitHub") == "GitHub"

    def test_normalize_url(self):
        assert normalize_url("https://example.com/a?x=1") == "https://example.com/a?x=1"
        assert normalize_url("youtube.com/watch?v=57qHpti9Ob4") == "https://youtube.com/watch?v=57qHpti9Ob4"
        assert normalize_url("localhost:5173/dashboard") == "http://localhost:5173/dashboard"
        assert normalize_url("edge://newtab") is None
        assert normalize_url("chrome://settings") is None
        assert normalize_url("about:blank") is None
        assert normalize_url("javascript:alert(1)") is None
        assert normalize_url("") is None

    def test_extract_urls_and_active_position(self):
        tabs = [
            {"index": 2, "title": "GitHub", "url": "github.com", "active": False},
            {"index": 0, "title": "New Tab", "url": None, "active": False},
            {"index": 1, "title": "YouTube", "url": "https://www.youtube.com/", "active": True},
        ]
        assert extract_restorable_tab_urls(tabs) == [
            "https://www.youtube.com/",
            "https://github.com",
        ]
        # index 0 had url=None so it is skipped; original index 1 becomes restorable pos 0
        assert get_restorable_active_tab_position(tabs, explicit_active_index=1) == 0

    def test_snss_and_history_index(self, tmp_path):
        prof = tmp_path / "UserData" / "Default"
        sess_dir = prof / "Sessions"
        sess_dir.mkdir(parents=True)

        # Write a synthetic History SQLite DB
        hist_db = prof / "History"
        conn = sqlite3.connect(str(hist_db))
        conn.execute("CREATE TABLE urls (url TEXT, title TEXT, visit_count INTEGER, last_visit_time INTEGER)")
        conn.execute("INSERT INTO urls VALUES (?, ?, ?, ?)", ("https://docs.python.org/3/", "3.12 Documentation", 5, 200))
        conn.execute("INSERT INTO urls VALUES (?, ?, ?, ?)", ("https://www.youtube.com/", "YouTube", 20, 100))
        conn.execute("INSERT INTO urls VALUES (?, ?, ?, ?)", ("https://accounts.google.com/bad-match", "Welcome", 10, 300))
        conn.commit()
        conn.close()

        # Write a synthetic SNSS v3 file
        snss_file = sess_dir / "Session_12345"
        snss_file.write_bytes(
            b"SNSS\x03\x00\x00\x00"
            + _make_snss_v3_record(1, 0, "https://example.org/snss", "SNSS Sample Page")
        )
        navs = _parse_snss_navigations(str(snss_file))
        assert ("SNSS Sample Page", "https://example.org/snss") in navs

        # Write Bookmarks JSON
        (prof / "Bookmarks").write_text(
            json.dumps({"roots": {"bookmark_bar": {"children": [{"type": "url", "name": "Example Bookmark", "url": "https://bookmark.test/"}]}}}),
            encoding="utf-8",
        )

        with patch(
            "omega.computer.browser_tabs.SUPPORTED_BROWSERS",
            {"msedge": {"id": "edge", "name": "Microsoft Edge", "exes": ("msedge.exe",), "user_data": str(tmp_path / "UserData")}},
        ):
            idx = _TitleUrlIndex("edge")
            assert idx.resolve("3.12 Documentation - Memory usage - 110 MB") == "https://docs.python.org/3/"
            assert idx.resolve("(4) YouTube - Inactive tab - 50 MB freed up") == "https://www.youtube.com/"
            assert idx.resolve("SNSS Sample Page") == "https://example.org/snss"
            assert idx.resolve("Example Bookmark") == "https://bookmark.test/"
            assert idx.resolve("Welcome to Python.org") is None


class TestWorkspaceBrowserPersistenceAndRestore:
    def _make_manager(self, tmp_path):
        db_file = str(tmp_path / "test_omega.db")
        mem = Memory(db_path=db_file)
        return WorkspaceManager(memory=mem, seed_defaults=False)

    def test_capture_edit_and_restore_multiple_browser_windows_and_tabs(self, tmp_path):
        mgr = self._make_manager(tmp_path)

        win1_tabs = [
            {"index": 0, "title": "ChatGPT", "url": "https://chatgpt.com/", "active": False},
            {"index": 1, "title": "YouTube", "url": "https://www.youtube.com/", "active": True},
            {"index": 2, "title": "GitHub", "url": "https://github.com/", "active": False},
        ]
        win2_tabs = [
            {"index": 0, "title": "Google", "url": "https://www.google.com/", "active": True},
        ]

        captured_windows = [
            {
                "app": "msedge",
                "title": "YouTube - Microsoft Edge",
                "exe": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                "target": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                "args": ["--os-upgraded-session"],
                "cwd": "",
                "rect": [10, 10, 900, 700],
                "width": 890,
                "height": 690,
                "state": "normal",
                "monitor": "\\\\.\\DISPLAY1",
                "browser": "edge",
                "tabs": win1_tabs,
                "active_tab_index": 1,
            },
            {
                "app": "msedge",
                "title": "Google - Microsoft Edge",
                "exe": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                "target": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                "args": [],
                "cwd": "",
                "rect": [910, 10, 1800, 700],
                "width": 890,
                "height": 690,
                "state": "maximized",
                "monitor": "\\\\.\\DISPLAY1",
                "browser": "edge",
                "tabs": win2_tabs,
                "active_tab_index": 0,
            },
            {
                "app": "notepad",
                "title": "notes.txt - Notepad",
                "exe": r"C:\Windows\System32\notepad.exe",
                "target": r"C:\Windows\System32\notepad.exe",
                "args": [],
                "cwd": "",
                "rect": [50, 50, 500, 500],
                "width": 450,
                "height": 450,
                "state": "normal",
                "monitor": "\\\\.\\DISPLAY1",
            },
        ]

        with patch("jarvis.workspaces.is_target_resolvable", return_value=True):
            res = mgr.capture_workspace("browser_test", description="Mixed test", windows=captured_windows)
            assert res["success"] is True

            details = mgr.get_workspace_details("browser_test")
            assert details is not None
            assert len(details["apps"]) == 3
            assert details["apps"][0]["tabs"] == win1_tabs
            assert details["apps"][0]["active_tab_index"] == 1
            assert details["apps"][1]["tabs"] == win2_tabs

            # Edit workspace metadata/rect and ensure tabs survive cleanly
            edit_res = mgr.edit_workspace("browser_test", description="Edited desc", apps=details["apps"])
            assert edit_res["success"] is True
            edited_details = mgr.get_workspace_details("browser_test")
            assert edited_details["apps"][0]["tabs"] == win1_tabs
            assert edited_details["apps"][1]["tabs"] == win2_tabs

        # Verify restoration launches both Edge windows with exact '--new-window <urls...>' and Notepad
        launch_calls = []

        def fake_open_app(target, args=None, cwd=None):
            launch_calls.append((target, list(args or [])))
            return {"success": True, "pid": 1000 + len(launch_calls)}

        with (
            patch("jarvis.workspaces.open_application", side_effect=fake_open_app),
            patch("jarvis.workspaces.get_open_windows", return_value=[]),
            patch("jarvis.workspaces.find_existing_browser_window_for_tabs", return_value=None),
            patch.object(mgr, "_start_reposition_thread") as mock_reposition,
            patch("jarvis.workspaces.time.sleep"),
        ):
            restore_res = mgr.restore_workspace("browser_test", delay=0.0, reposition_windows=True)

        assert restore_res["success"] is True
        assert restore_res["apps_launched"] == 3
        assert launch_calls[0][1] == [
            "--new-window",
            "https://chatgpt.com/",
            "https://www.youtube.com/",
            "https://github.com/",
        ]
        assert launch_calls[1][1] == [
            "--new-window",
            "https://www.google.com/",
        ]
        assert "notepad.exe" in launch_calls[2][0].lower()
        mock_reposition.assert_called_once()

    def test_restore_reuses_existing_matching_browser_window(self, tmp_path):
        mgr = self._make_manager(tmp_path)
        tabs = [
            {"index": 0, "title": "A", "url": "https://a.example/", "active": True},
            {"index": 1, "title": "B", "url": "https://b.example/", "active": False},
        ]
        mgr.memory.create_workspace("reuse_test")
        mgr.memory.save_workspace_snapshot(
            "reuse_test",
            {
                "captured_at": "2026-12-10T10:00:00",
                "windows": [
                    {
                        "app": "chrome",
                        "title": "A - Google Chrome",
                        "exe": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                        "target": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                        "browser": "chrome",
                        "tabs": tabs,
                        "active_tab_index": 0,
                        "state": "normal",
                    }
                ],
            },
        )

        with (
            patch("jarvis.workspaces.open_application") as mock_open,
            patch("jarvis.workspaces.get_open_windows", return_value=[{"hwnd": 777, "app": "chrome", "exe": "chrome.exe"}]),
            patch("jarvis.workspaces.find_existing_browser_window_for_tabs", return_value=777),
            patch.object(mgr, "_start_reposition_thread") as mock_repo,
        ):
            res = mgr.restore_workspace("reuse_test", delay=0.0, reposition_windows=True)

        assert res["success"] is True
        assert res["apps_already_running"] == 1
        assert res["apps_launched"] == 0
        mock_open.assert_not_called()
        tracked = mock_repo.call_args[0][0]
        assert tracked[0]["_matched_hwnd"] == 777

    def test_backward_compatible_legacy_snapshot_without_tabs(self, tmp_path):
        mgr = self._make_manager(tmp_path)
        mgr.memory.create_workspace("legacy_ws")
        mgr.memory.save_workspace_snapshot(
            "legacy_ws",
            {
                "captured_at": "2026-11-01T10:00:00",
                "windows": [
                    {
                        "app": "msedge",
                        "title": "Microsoft Edge",
                        "exe": "msedge.exe",
                        "target": "msedge.exe",
                        "args": "",
                        "cwd": "",
                        "state": "normal",
                    }
                ],
            },
        )

        with (
            patch("jarvis.workspaces.open_application", return_value={"success": True, "pid": 42}) as mock_open,
            patch("jarvis.workspaces.get_open_windows", return_value=[]),
            patch.object(mgr, "_start_reposition_thread"),
        ):
            res = mgr.restore_workspace("legacy_ws", delay=0.0)

        assert res["success"] is True
        assert res["apps_launched"] == 1
        mock_open.assert_called_once_with("msedge.exe")
