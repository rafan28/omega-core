"""
Comprehensive End-to-End Tests for Workspace Editing in Omega / Jarvis Core.

Verifies:
1. Inspecting and editing all workspace properties:
   - Workspace Name (renaming across workspaces, workspace_apps, workspace_snapshots)
   - Workspace Description
   - Workspace Category
2. Modifying applications in a workspace:
   - Adding applications
   - Removing applications
   - Modifying launch targets, arguments (args), and working directory (cwd)
3. Window geometry and placement:
   - Window rect [x, y, width, height]
   - Window state (normal, maximized, minimized)
   - Monitor assignment
   - Snapshot synchronization
4. Database persistence and survival across restarts
5. Clear separation between editing (data update) and restoration (process launch)
6. Edge case validations (duplicate names, empty names, nonexistent workspaces)
"""

import os
import sys
import json
import pytest
from datetime import datetime
from fastapi.testclient import TestClient

# Ensure root directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from jarvis.memory import Memory
from jarvis.workspaces import WorkspaceManager
from jarvis.config import get
from api.main import app


AUTH_HEADERS = {"X-API-Key": get("api_key", "")}


@pytest.fixture
def temp_wm(tmp_path):
    """Create a WorkspaceManager with an isolated SQLite database."""
    db_file = str(tmp_path / "test_memory.db")
    memory = Memory(db_path=db_file)
    wm = WorkspaceManager(memory=memory)
    return wm, memory


@pytest.fixture
def api_client(tmp_path, monkeypatch):
    """FastAPI TestClient with an isolated workspace database."""
    db_file = str(tmp_path / "api_test_memory.db")
    isolated_memory = Memory(db_path=db_file)
    isolated_wm = WorkspaceManager(memory=isolated_memory)

    from api.dependencies import get_workspace_manager
    app.dependency_overrides[get_workspace_manager] = lambda: isolated_wm

    client = TestClient(app, headers=AUTH_HEADERS)
    yield client, isolated_wm, isolated_memory
    app.dependency_overrides.clear()


class TestWorkspaceEditingBackend:
    """Test suite for WorkspaceManager and MemoryManager workspace editing."""

    def test_create_and_read_workspace_with_all_properties(self, temp_wm):
        wm, memory = temp_wm
        
        # Create workspace with detailed app configurations
        apps = [
            {
                "app_name": "VS Code",
                "executable_path": "code",
                "args": "--new-window C:\\repo",
                "cwd": "C:\\repo",
                "rect": [50, 50, 1200, 800],
                "state": "normal",
                "monitor": "\\\\.\\DISPLAY1",
            },
            {
                "app_name": "Terminal",
                "executable_path": "wt",
                "args": "-d C:\\repo",
                "cwd": "C:\\repo",
                "rect": [1260, 50, 640, 800],
                "state": "maximized",
                "monitor": "\\\\.\\DISPLAY1",
            }
        ]

        res = wm.create_workspace("dev_project", description="Dev environment", apps=apps, category="Dev")
        assert res["success"] is True

        details = wm.get_workspace_details("dev_project")
        assert details is not None
        assert details["name"] == "dev_project"
        assert details["description"] == "Dev environment"
        assert details["category"] == "Dev"
        assert details["app_count"] == 2
        assert len(details["apps"]) == 2

        app0 = details["apps"][0]
        assert app0["app_name"] == "VS Code"
        assert app0["executable_path"] == "code"
        assert app0["args"] == "--new-window C:\\repo"
        assert app0["cwd"] == "C:\\repo"
        assert app0["rect"] == [50, 50, 1200, 800]
        assert app0["state"] == "normal"
        assert app0["monitor"] == "\\\\.\\DISPLAY1"

    def test_edit_workspace_properties_name_description_category(self, temp_wm):
        wm, memory = temp_wm

        wm.create_workspace("alpha", description="Old description", category="General")

        # Edit name, description, and category
        res = wm.edit_workspace("alpha", new_name="beta", description="New description", category="Engineering")
        assert res["success"] is True
        assert res["workspace"] == "beta"

        # Old name should no longer exist
        assert wm.get_workspace_details("alpha") is None

        # New name should exist with updated fields
        details = wm.get_workspace_details("beta")
        assert details is not None
        assert details["name"] == "beta"
        assert details["description"] == "New description"
        assert details["category"] == "Engineering"

    def test_edit_applications_add_remove_modify_targets(self, temp_wm):
        wm, memory = temp_wm

        # Initial workspace with 2 apps
        initial_apps = [
            {"app_name": "App1", "executable_path": "app1.exe"},
            {"app_name": "App2", "executable_path": "app2.exe"},
        ]
        wm.create_workspace("my_ws", apps=initial_apps)

        # Modify: remove App1, modify App2, add App3
        updated_apps = [
            {
                "app_name": "App2_Modified",
                "executable_path": "app2_new.exe",
                "args": "--flag",
                "cwd": "C:\\work",
                "rect": [10, 20, 900, 700],
                "state": "maximized",
                "monitor": "Primary",
            },
            {
                "app_name": "App3_Added",
                "executable_path": "app3.exe",
                "args": "",
                "cwd": "",
                "rect": [920, 20, 900, 700],
                "state": "normal",
                "monitor": "Secondary",
            }
        ]

        res = wm.edit_workspace("my_ws", apps=updated_apps)
        assert res["success"] is True

        details = wm.get_workspace_details("my_ws")
        assert details["app_count"] == 2
        app_names = [a["app_name"] for a in details["apps"]]
        assert "App1" not in app_names
        assert "App2_Modified" in app_names
        assert "App3_Added" in app_names

        mod_app = next(a for a in details["apps"] if a["app_name"] == "App2_Modified")
        assert mod_app["executable_path"] == "app2_new.exe"
        assert mod_app["args"] == "--flag"
        assert mod_app["cwd"] == "C:\\work"
        assert mod_app["rect"] == [10, 20, 900, 700]
        assert mod_app["state"] == "maximized"

    def test_snapshot_synchronization_on_edit(self, temp_wm):
        """Verify that editing apps updates the workspace snapshot so restoration restores edited apps."""
        wm, memory = temp_wm

        wm.create_workspace("sync_test", apps=[{"app_name": "OldApp", "executable_path": "notepad.exe"}])
        snap1 = memory.get_latest_snapshot("sync_test")
        assert snap1 is not None
        assert snap1["snapshot_data"]["windows"][0]["app"] == "OldApp"

        # Edit workspace with new apps
        wm.edit_workspace("sync_test", apps=[
            {"app_name": "NewApp", "executable_path": "calc.exe", "rect": [100, 100, 500, 400]}
        ])

        snap2 = memory.get_latest_snapshot("sync_test")
        assert snap2 is not None
        windows = snap2["snapshot_data"]["windows"]
        assert len(windows) == 1
        assert windows[0]["app"] == "NewApp"
        assert windows[0]["target"] == "calc.exe"
        assert windows[0]["rect"] == [100, 100, 500, 400]

    def test_database_persistence_across_manager_reinstantiation(self, tmp_path):
        """Verify that changes persist in SQLite even after instantiating a completely new manager."""
        db_file = str(tmp_path / "persist_test.db")
        mem1 = Memory(db_path=db_file)
        wm1 = WorkspaceManager(memory=mem1)

        wm1.create_workspace("persistent_ws", description="v1", category="Dev", apps=[{"app_name": "A1", "executable_path": "a1.exe"}])
        wm1.edit_workspace(
            "persistent_ws",
            new_name="persistent_ws_v2",
            description="v2",
            category="Production",
            apps=[
                {
                    "app_name": "A2",
                    "executable_path": "a2.exe",
                    "args": "-x",
                    "cwd": "C:\\data",
                    "rect": [200, 200, 800, 600],
                    "state": "minimized",
                    "monitor": "Display1",
                }
            ]
        )

        # Reinstantiate
        mem2 = Memory(db_path=db_file)
        wm2 = WorkspaceManager(memory=mem2)

        assert wm2.get_workspace_details("persistent_ws") is None
        d = wm2.get_workspace_details("persistent_ws_v2")
        assert d is not None
        assert d["description"] == "v2"
        assert d["category"] == "Production"
        assert d["app_count"] == 1
        app = d["apps"][0]
        assert app["app_name"] == "A2"
        assert app["executable_path"] == "a2.exe"
        assert app["args"] == "-x"
        assert app["cwd"] == "C:\\data"
        assert app["rect"] == [200, 200, 800, 600]
        assert app["state"] == "minimized"
        assert app["monitor"] == "Display1"

    def test_validation_empty_and_duplicate_names(self, temp_wm):
        wm, memory = temp_wm
        wm.create_workspace("desk1")
        wm.create_workspace("desk2")

        # Empty name rejection
        res_empty = wm.edit_workspace("desk1", new_name="   ")
        assert res_empty["success"] is False
        assert "empty" in res_empty["error"].lower()

        # Duplicate name rejection
        res_dup = wm.edit_workspace("desk1", new_name="desk2")
        assert res_dup["success"] is False
        assert "already exists" in res_dup["error"].lower()

        # Nonexistent workspace
        res_nonexistent = wm.edit_workspace("phantom", new_name="real")
        assert res_nonexistent["success"] is False
        assert "not found" in res_nonexistent["error"].lower()


class TestWorkspaceEditingAPI:
    """Test suite for HTTP REST API endpoints."""

    def test_api_put_edit_workspace_full_payload(self, api_client):
        client, wm, memory = api_client

        # 1. Create workspace
        create_res = client.post("/workspaces/", json={
            "name": "initial_desk",
            "description": "Initial description",
            "category": "Testing",
            "apps": ["notepad.exe"]
        })
        assert create_res.status_code == 201

        # 2. Get details
        get_res1 = client.get("/workspaces/initial_desk")
        assert get_res1.status_code == 200
        assert get_res1.json()["name"] == "initial_desk"

        # 3. PUT update all properties
        put_payload = {
            "new_name": "updated_desk",
            "description": "Fully updated description",
            "category": "Workflow",
            "apps": [
                {
                    "app_name": "Editor",
                    "executable_path": "code",
                    "args": "C:\\project",
                    "cwd": "C:\\project",
                    "rect": [0, 0, 1920, 1080],
                    "state": "maximized",
                    "monitor": "\\\\.\\DISPLAY1",
                },
                {
                    "app_name": "Browser",
                    "executable_path": "chrome.exe",
                    "args": "https://google.com",
                    "cwd": "",
                    "rect": [100, 100, 1200, 900],
                    "state": "normal",
                    "monitor": "\\\\.\\DISPLAY2",
                }
            ]
        }

        put_res = client.put("/workspaces/initial_desk", json=put_payload)
        assert put_res.status_code == 200
        assert put_res.json()["success"] is True

        # 4. Old name returns 404
        assert client.get("/workspaces/initial_desk").status_code == 404

        # 5. New name returns full updated configuration
        get_res2 = client.get("/workspaces/updated_desk")
        assert get_res2.status_code == 200
        body = get_res2.json()
        assert body["name"] == "updated_desk"
        assert body["description"] == "Fully updated description"
        assert body["category"] == "Workflow"
        assert body["app_count"] == 2
        assert len(body["apps"]) == 2

        app1 = body["apps"][0]
        assert app1["app_name"] == "Editor"
        assert app1["args"] == "C:\\project"
        assert app1["rect"] == [0, 0, 1920, 1080]
        assert app1["state"] == "maximized"

        app2 = body["apps"][1]
        assert app2["app_name"] == "Browser"
        assert app2["executable_path"] == "chrome.exe"
        assert app2["rect"] == [100, 100, 1200, 900]
        assert app2["state"] == "normal"

    def test_api_put_edit_duplicate_name_error(self, api_client):
        client, wm, memory = api_client

        client.post("/workspaces/", json={"name": "ws_one"})
        client.post("/workspaces/", json={"name": "ws_two"})

        res = client.put("/workspaces/ws_one", json={"new_name": "ws_two"})
        assert res.status_code == 400
        assert "already exists" in res.json()["detail"].lower()
