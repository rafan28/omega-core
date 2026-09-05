"""
Tests for the ActionDispatcher.

Tests intent routing, handler methods, and the Resume Mode
fallback chain.
"""

import pytest
from unittest.mock import patch, MagicMock, PropertyMock
from jarvis.dispatcher import ActionDispatcher


class TestActionDispatcher:
    """Tests for ActionDispatcher."""

    def setup_method(self):
        """Create dispatcher with mocked dependencies."""
        self.mock_memory = MagicMock()
        self.mock_workspace_mgr = MagicMock()
        self.mock_pipeline = MagicMock()

        self.dispatcher = ActionDispatcher(
            memory=self.mock_memory,
            workspace_manager=self.mock_workspace_mgr,
            pipeline=self.mock_pipeline,
        )

    @patch.object(ActionDispatcher, "_handle_get_system_info")
    def test_dispatch_routes_to_handler(self, mock_handler):
        """Dispatch should route to the correct handler."""
        mock_handler.return_value = {
            "action_taken": True,
            "tool": "get_system_info",
            "message": "System info retrieved.",
            "result": {},
        }

        with patch.object(
            self.dispatcher.classifier, "classify",
            return_value={"tool": "get_system_info", "arguments": {}},
        ):
            self.mock_workspace_mgr.list_workspaces.return_value = []
            result = self.dispatcher.dispatch("why is my PC slow?")

        assert result["action_taken"] is True
        assert result["tool"] == "get_system_info"

    def test_dispatch_chat_returns_no_action(self):
        """Chat intent should return action_taken=False."""
        with patch.object(
            self.dispatcher.classifier, "classify",
            return_value={"tool": "chat", "arguments": {}},
        ):
            self.mock_workspace_mgr.list_workspaces.return_value = []
            result = self.dispatcher.dispatch("hello jarvis")

        assert result["action_taken"] is False
        assert result["tool"] == "chat"

    def test_handle_launch_workspace_success(self):
        """Successful workspace launch should return action_taken=True."""
        self.mock_workspace_mgr.launch_workspace.return_value = {
            "success": True,
            "workspace": "coding",
            "apps_launched": 3,
        }

        result = self.dispatcher._handle_launch_workspace({"name": "coding"})
        assert result["action_taken"] is True
        assert "3 apps" in result["message"]

    def test_handle_launch_workspace_no_name(self):
        """Missing workspace name should return action_taken=False."""
        result = self.dispatcher._handle_launch_workspace({})
        assert result["action_taken"] is False
        assert "No workspace name" in result["message"]

    def test_handle_launch_workspace_not_found(self):
        """Non-existent workspace should return failure."""
        self.mock_workspace_mgr.launch_workspace.return_value = {
            "success": False,
            "error": "Workspace 'unknown' not found.",
        }

        result = self.dispatcher._handle_launch_workspace({"name": "unknown"})
        assert result["action_taken"] is False

    def test_handle_capture_snapshot(self):
        """Snapshot capture should return success."""
        self.mock_workspace_mgr.capture_snapshot.return_value = {
            "success": True,
            "workspace": "coding",
            "windows_captured": 5,
        }

        result = self.dispatcher._handle_capture_snapshot(
            {"workspace_name": "coding"}
        )
        assert result["action_taken"] is True
        assert "5 windows" in result["message"]

    def test_handle_open_application(self):
        """Open application should call actions.open_application."""
        with patch("jarvis.dispatcher.open_application") as mock_open:
            mock_open.return_value = {"success": True, "app": "notepad", "pid": 1234}
            result = self.dispatcher._handle_open_application({"app_name": "notepad"})

        assert result["action_taken"] is True
        assert "notepad" in result["message"]

    def test_handle_get_system_info(self):
        """System info should return formatted stats."""
        with patch("jarvis.dispatcher.get_system_info") as mock_info:
            mock_info.return_value = {
                "success": True,
                "cpu_percent": 45.0,
                "ram_percent": 60.0,
                "ram_used_gb": 9.6,
                "ram_total_gb": 16.0,
                "disk_percent": 70.0,
            }
            result = self.dispatcher._handle_get_system_info({})

        assert result["action_taken"] is True
        assert "45.0%" in result["message"]

    def test_handle_resume_project_with_snapshot(self):
        """Resume with snapshot available should restore from snapshot."""
        self.mock_memory.get_project.return_value = {
            "name": "jarvis-core",
            "last_active": "2026-09-01T12:00:00",
            "total_seconds": 3600,
        }
        self.mock_memory.get_project_files.return_value = []
        self.mock_pipeline.search.return_value = []
        self.mock_memory.get_latest_snapshot.return_value = {
            "workspace_name": "jarvis-core",
            "snapshot_data": {"windows": []},
        }
        self.mock_workspace_mgr.restore_from_snapshot.return_value = {
            "success": True,
            "restored": 3,
        }

        result = self.dispatcher._handle_resume_project(
            {"project_name": "jarvis-core"}
        )
        assert result["action_taken"] is True
        assert result["result"]["method"] == "snapshot_restore"

    def test_handle_resume_project_with_workspace(self):
        """Resume without snapshot should fall back to workspace launch."""
        self.mock_memory.get_project.return_value = {
            "name": "jarvis-core",
            "last_active": "2026-09-01T12:00:00",
            "total_seconds": 3600,
        }
        self.mock_memory.get_project_files.return_value = []
        self.mock_pipeline.search.return_value = []
        self.mock_memory.get_latest_snapshot.return_value = None
        self.mock_memory.get_workspace.return_value = {"name": "jarvis-core"}
        self.mock_workspace_mgr.launch_workspace.return_value = {
            "success": True,
            "apps_launched": 2,
        }

        result = self.dispatcher._handle_resume_project(
            {"project_name": "jarvis-core"}
        )
        assert result["action_taken"] is True
        assert result["result"]["method"] == "workspace_launch"

    def test_handle_resume_project_no_name(self):
        """Resume without project name should fail."""
        result = self.dispatcher._handle_resume_project({})
        assert result["action_taken"] is False

    def test_dispatch_handles_exception(self):
        """Dispatch should handle unexpected exceptions gracefully."""
        with patch.object(
            self.dispatcher.classifier, "classify",
            side_effect=Exception("Something broke"),
        ):
            self.mock_workspace_mgr.list_workspaces.return_value = []
            result = self.dispatcher.dispatch("test")

        assert result["action_taken"] is False
        assert result["tool"] == "error"
