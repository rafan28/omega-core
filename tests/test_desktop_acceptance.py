"""
End-to-end acceptance tests for Omega Workspaces (Phase 9 Tests A through F).
Tests real SQLite storage, process discovery, window capture, restoration,
duplication, renaming, and search routing.
"""

import os
import sqlite3
import pytest
from jarvis.workspaces import WorkspaceManager, is_target_resolvable
from jarvis.memory import Memory
from omega.search.service import SearchService


class TestDesktopAcceptanceSuite:
    """Acceptance test suite executing Tests A through F directly."""

    @classmethod
    def setup_class(cls):
        cls.wm = WorkspaceManager()
        cls.memory = cls.wm.memory
        cls.test_ws_name = "test_e2e_acceptance_profile"
        cls.test_dup_name = "test_e2e_acceptance_dup"
        cls.test_renamed_name = "test_e2e_acceptance_renamed"

    @classmethod
    def teardown_class(cls):
        for name in [cls.test_ws_name, cls.test_dup_name, cls.test_renamed_name, "test_e2e_manual"]:
            try:
                cls.wm.delete_workspace(name)
            except Exception:
                pass

    def test_a_capture_current_desktop_state(self):
        """
        TEST A: State Capture (save state)
        Verify that open windows are captured with real process names, executable targets,
        arguments, working directories, geometry, and restorable flags.
        """
        captured = self.wm.capture_desktop_state()
        assert isinstance(captured, list)
        print(f"\n[Test A] Captured {len(captured)} desktop windows.")

        # Check structure of each window
        for w in captured:
            assert "app" in w
            assert "title" in w
            assert "target" in w
            assert "rect" in w
            assert "state" in w
            assert "is_restorable" in w
            # Ensure excluded background processes are not present
            assert w["title"] != "Program Manager"
            assert w["app"].lower() not in ("searchhost", "textinputhost", "dwm")

        # Save desktop state into a real profile
        res = self.wm.capture_workspace(name=self.test_ws_name, description="Test A Desktop Capture")
        assert res["success"] is True
        assert res["apps_captured"] == len(captured)

        # Check SQLite jarvis_memory.db directly
        conn = sqlite3.connect(self.memory.db_path)
        cur = conn.cursor()
        cur.execute("SELECT name, description FROM workspaces WHERE name = ?", (self.test_ws_name,))
        row = cur.fetchone()
        assert row is not None
        assert row[0] == self.test_ws_name

        cur.execute("SELECT app_name, executable_path, state FROM workspace_apps WHERE workspace_name = ?", (self.test_ws_name,))
        apps = cur.fetchall()
        assert len(apps) == len(captured)

        cur.execute("SELECT snapshot_data FROM workspace_snapshots WHERE workspace_name = ?", (self.test_ws_name,))
        snap_row = cur.fetchone()
        assert snap_row is not None
        conn.close()

    def test_b_create_manual_workspace_profile(self):
        """
        TEST B: Manual Workspace Creation (create workspace)
        Verify that apps can be configured with arguments, cwd, geometry, and state,
        persisting consistently to SQLite.
        """
        manual_apps = [
            {
                "app_name": "Notepad",
                "executable_path": "notepad",
                "args": "",
                "cwd": "",
                "rect": [50, 50, 700, 500],
                "state": "normal"
            },
            {
                "app_name": "VS Code",
                "executable_path": "code",
                "args": "--reuse-window",
                "cwd": os.getcwd(),
                "rect": [100, 100, 1200, 800],
                "state": "maximized"
            }
        ]
        res = self.wm.create_workspace(
            name="test_e2e_manual",
            description="Manual test workspace profile",
            apps=manual_apps
        )
        assert res["success"] is True

        # Verify storage consistency in SQLite
        conn = sqlite3.connect(self.memory.db_path)
        cur = conn.cursor()
        cur.execute("SELECT app_name, executable_path, state, args, cwd FROM workspace_apps WHERE workspace_name = ? ORDER BY launch_order ASC", ("test_e2e_manual",))
        rows = cur.fetchall()
        conn.close()

        assert len(rows) == 2
        assert rows[0][0] == "Notepad"
        assert rows[0][1] == "notepad"
        assert rows[1][0] == "VS Code"
        assert rows[1][1] == "code"
        assert rows[1][2] == "maximized"
        assert rows[1][3] == "--reuse-window"

    def test_c_restore_workspace_and_process_reuse(self):
        """
        TEST C: Restore Workspace (restore <name>)
        Verify that already-running applications are detected and reused without launching
        duplicate instances, and status details are returned.
        """
        # Restore preconfigured 'coding' workspace with skip_if_running=True (standard desktop restore mode)
        res = self.wm.restore_workspace("coding", skip_if_running=True, reposition_windows=False)
        assert res["success"] is True
        assert res["workspace"] == "coding"
        assert "details" in res
        assert "already_running" in res or "launched" in res
        print(f"\n[Test C] Restore coding outcome: {res.get('message')}")

    def test_d_listing_and_target_verification(self):
        """
        TEST D: Listing and Management (list workspaces)
        Verify that all preconfigured (coding, study, gaming) and custom workspaces
        are returned with app counts, restorable status, and missing targets.
        """
        workspaces = self.wm.list_workspaces()
        names = [w["name"] for w in workspaces]
        print(f"\n[Test D] Saved workspaces: {names}")

        # Verify preconfigured profiles are unified in SQLite
        assert "coding" in names
        assert "study" in names
        assert "gaming" in names
        assert self.test_ws_name in names

        # Verify each workspace has is_restorable flag and metadata
        for ws in workspaces:
            assert "app_count" in ws
            assert "apps" in ws
            assert "is_restorable" in ws
            assert "missing_apps" in ws
            assert "created_at" in ws
            if ws["name"] == "coding":
                assert ws["is_restorable"] is True
                assert ws["app_count"] >= 2

    def test_e_duplicate_and_rename_workspace(self):
        """
        TEST E: Duplication and Renaming
        Verify that duplicate copies apps & snapshots, and rename updates SQLite cleanly.
        """
        # Duplicate
        dup_res = self.wm.duplicate_workspace(self.test_ws_name, self.test_dup_name)
        assert dup_res["success"] is True
        assert dup_res["workspace"] == self.test_dup_name

        # Verify duplicate in SQLite
        conn = sqlite3.connect(self.memory.db_path)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM workspace_apps WHERE workspace_name = ?", (self.test_dup_name,))
        count = cur.fetchone()[0]
        assert count > 0

        # Rename
        ren_res = self.wm.rename_workspace(self.test_dup_name, self.test_renamed_name)
        assert ren_res["success"] is True
        assert ren_res["workspace"] == self.test_renamed_name

        cur.execute("SELECT name FROM workspaces WHERE name = ?", (self.test_renamed_name,))
        assert cur.fetchone() is not None
        cur.execute("SELECT name FROM workspaces WHERE name = ?", (self.test_dup_name,))
        assert cur.fetchone() is None
        conn.close()

    def test_f_search_integration_and_deterministic_routing(self):
        """
        TEST F: Search Integration and Deterministic Routing
        Verify that typing workspace commands in Universal Search routes directly to
        workspace intents without falling back to file search or web search.
        """
        search_svc = SearchService()

        # 1. 'save state'
        res = search_svc.search("save state")
        assert len(res) > 0
        assert res[0]["type"] == "workspace"
        assert res[0]["command"] == "__capture_preview__"

        # 2. 'save workspace as my_desk'
        res = search_svc.search("save workspace as my_desk")
        assert len(res) > 0
        assert res[0]["type"] == "workspace"
        assert res[0]["command"] == "__save_workspace__:my_desk"

        # 3. 'create workspace'
        res = search_svc.search("create workspace")
        assert len(res) > 0
        assert res[0]["type"] == "workspace"
        assert res[0]["command"] == "__create_workspace__"

        # 4. 'list workspaces'
        res = search_svc.search("list workspaces")
        assert len(res) > 0
        assert res[0]["type"] == "workspace"
        assert res[0]["command"] == "__list_workspaces__"

        # 5. 'restore coding'
        res = search_svc.search("restore coding")
        assert len(res) > 0
        assert res[0]["type"] == "workspace"
        assert res[0]["command"] == "__restore__:coding"

        # 6. 'coding workspace'
        res = search_svc.search("coding workspace")
        assert len(res) > 0
        assert res[0]["type"] == "workspace"

        # 7. 'coding' directly
        res = search_svc.search("coding")
        assert len(res) > 0
        top_types = [r["type"] for r in res[:3]]
        assert "workspace" in top_types

        # 8. 'restore unknown_desk'
        res = search_svc.search("restore unknown_desk")
        assert len(res) > 0
        assert res[0]["type"] == "workspace"
        assert res[0]["command"] == "__restore__:unknown_desk"

        print("\n[Test F] All Universal Search deterministic routes verified successfully.")
