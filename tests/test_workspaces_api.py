"""
Tests for Workspace and Action API endpoints.

Tests the REST API routes for workspace CRUD, launch, snapshot,
restore, and action dispatch endpoints.
"""

import pytest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    """Create a test client with mocked dependencies."""
    # Mock all shared state before importing the app
    with patch("api.main.Memory") as MockMemory, \
         patch("api.main.EmbeddingPipeline") as MockPipeline, \
         patch("api.main.DailySummarizer") as MockSummarizer, \
         patch("api.main.ContextBuilder") as MockContext, \
         patch("api.main.ProjectManager") as MockProject, \
         patch("api.main.WorkspaceManager") as MockWorkspace, \
         patch("api.main.ActionDispatcher") as MockDispatcher, \
         patch("api.main.MemoryRetention") as MockRetention, \
         patch("api.main.PrivacyManager") as MockPrivacy, \
         patch("api.main.ActivityTracker") as MockTracker, \
         patch("api.main.JarvisScheduler") as MockScheduler, \
         patch("api.main.get") as mock_get, \
         patch("api.middleware.get") as mock_middleware_get:

        mock_get.return_value = "test-api-key"
        mock_middleware_get.return_value = "test-api-key"

        from api.main import app
        client = TestClient(app, headers={"X-API-Key": "test-api-key"})
        yield client


class TestWorkspaceAPI:
    """Tests for workspace API endpoints."""

    def test_list_workspaces(self, client):
        """GET /workspaces/ should return workspace list."""
        import api.main as api_main
        api_main.workspace_manager = MagicMock()
        api_main.workspace_manager.list_workspaces.return_value = [
            {"name": "coding", "app_count": 2, "apps": ["code", "chrome"]}
        ]

        response = client.get("/workspaces/")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert data["workspaces"][0]["name"] == "coding"

    def test_create_workspace(self, client):
        """POST /workspaces/ should create a workspace."""
        import api.main as api_main
        api_main.workspace_manager = MagicMock()
        api_main.workspace_manager.create_workspace.return_value = {
            "success": True,
            "workspace": "gaming",
            "apps": ["steam", "discord"],
        }

        response = client.post(
            "/workspaces/",
            json={"name": "gaming", "apps": ["steam", "discord"]},
        )
        assert response.status_code == 201

    def test_create_workspace_duplicate(self, client):
        """POST /workspaces/ with existing name should return 409."""
        import api.main as api_main
        api_main.workspace_manager = MagicMock()
        api_main.workspace_manager.create_workspace.return_value = {
            "success": False,
            "error": "Workspace 'coding' already exists.",
        }

        response = client.post(
            "/workspaces/",
            json={"name": "coding"},
        )
        assert response.status_code == 409

    def test_delete_workspace(self, client):
        """DELETE /workspaces/{name} should delete."""
        import api.main as api_main
        api_main.workspace_manager = MagicMock()
        api_main.workspace_manager.delete_workspace.return_value = {
            "success": True,
            "workspace": "coding",
            "message": "Workspace deleted.",
        }

        response = client.delete("/workspaces/coding")
        assert response.status_code == 200


class TestActionAPI:
    """Tests for action API endpoints."""

    def test_system_info(self, client):
        """GET /actions/system-info should return system stats."""
        with patch("api.routes.actions.get_system_info") as mock_info:
            mock_info.return_value = {
                "success": True,
                "cpu_percent": 25.0,
                "ram_percent": 50.0,
                "ram_used_gb": 8.0,
                "ram_total_gb": 16.0,
                "disk_percent": 60.0,
                "top_processes": [],
            }
            response = client.get("/actions/system-info")

        assert response.status_code == 200
        data = response.json()
        assert data["cpu_percent"] == 25.0

    def test_open_app(self, client):
        """POST /actions/open-app should open an application."""
        with patch("api.routes.actions.open_application") as mock_open:
            mock_open.return_value = {
                "success": True,
                "action": "open_application",
                "app": "notepad",
                "pid": 1234,
            }
            response = client.post(
                "/actions/open-app",
                json={"app_name": "notepad"},
            )

        assert response.status_code == 200
        assert response.json()["success"] is True

    def test_open_url(self, client):
        """POST /actions/open-url should open a URL."""
        with patch("api.routes.actions.open_url") as mock_url:
            mock_url.return_value = {
                "success": True,
                "action": "open_url",
                "url": "https://github.com",
            }
            response = client.post(
                "/actions/open-url",
                json={"url": "https://github.com"},
            )

        assert response.status_code == 200

    def test_dispatch(self, client):
        """POST /actions/dispatch should classify and route."""
        import api.main as api_main
        api_main.dispatcher = MagicMock()
        api_main.dispatcher.dispatch.return_value = {
            "action_taken": True,
            "tool": "get_system_info",
            "message": "System info retrieved.",
            "result": {},
        }

        response = client.post(
            "/actions/dispatch",
            json={"message": "why is my PC slow?"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["action_taken"] is True
