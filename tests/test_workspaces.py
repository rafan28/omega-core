"""
Tests for the WorkspaceManager.

Tests workspace CRUD, launch, snapshot capture, snapshot restore,
and listing operations with mocked dependencies.
"""

import pytest
from unittest.mock import patch, MagicMock, call
from jarvis.workspaces import WorkspaceManager, APP_EXECUTABLES


class TestWorkspaceManager:
    """Tests for WorkspaceManager."""

    def setup_method(self):
        """Create a manager with a mocked Memory instance."""
        with patch("jarvis.workspaces.Memory") as MockMemory:
            self.mock_memory = MockMemory.return_value
            self.manager = WorkspaceManager()

    def test_create_workspace_success(self):
        """Creating a new workspace should call memory and return success."""
        self.mock_memory.create_workspace.return_value = True

        result = self.manager.create_workspace(
            name="coding", description="Dev setup", apps=["vs code", "chrome"]
        )

        assert result["success"] is True
        assert result["workspace"] == "coding"
        assert result["apps"] == ["vs code", "chrome"]
        self.mock_memory.create_workspace.assert_called_once_with("coding", "Dev setup")
        # Should add each app with the mapped executable
        assert self.mock_memory.add_app_to_workspace.call_count == 2
        self.mock_memory.add_app_to_workspace.assert_any_call(
            "coding", "vs code", executable_path="code", launch_order=0
        )
        self.mock_memory.add_app_to_workspace.assert_any_call(
            "coding", "chrome", executable_path="chrome", launch_order=1
        )

    def test_create_workspace_no_apps(self):
        """Creating a workspace without apps should still succeed."""
        self.mock_memory.create_workspace.return_value = True

        result = self.manager.create_workspace(name="minimal")

        assert result["success"] is True
        assert result["apps"] == []
        self.mock_memory.add_app_to_workspace.assert_not_called()

    def test_create_workspace_already_exists(self):
        """Duplicate workspace name should return failure."""
        self.mock_memory.create_workspace.return_value = False

        result = self.manager.create_workspace(name="coding")

        assert result["success"] is False
        assert "already exists" in result["error"]

    def test_create_workspace_unknown_app_uses_name_as_executable(self):
        """Unknown app names should use the raw name as the executable."""
        self.mock_memory.create_workspace.return_value = True

        result = self.manager.create_workspace(
            name="custom", apps=["MyCustomApp"]
        )

        assert result["success"] is True
        self.mock_memory.add_app_to_workspace.assert_called_once_with(
            "custom", "MyCustomApp", executable_path="MyCustomApp", launch_order=0
        )

    @patch("jarvis.workspaces.open_application")
    @patch("jarvis.workspaces.time")
    def test_launch_workspace_success(self, mock_time, mock_open):
        """Launching should open each app and update last_used."""
        self.mock_memory.get_workspace.return_value = {"name": "coding"}
        self.mock_memory.get_workspace_apps.return_value = [
            {"app_name": "VS Code", "executable_path": "code"},
            {"app_name": "Chrome", "executable_path": "chrome"},
        ]
        mock_open.return_value = {"success": True}

        result = self.manager.launch_workspace("coding")

        assert result["success"] is True
        assert result["apps_launched"] == 2
        assert mock_open.call_count == 2
        self.mock_memory.update_workspace_used.assert_called_once_with("coding")

    def test_launch_workspace_not_found(self):
        """Launching a non-existent workspace should fail."""
        self.mock_memory.get_workspace.return_value = None

        result = self.manager.launch_workspace("unknown")

        assert result["success"] is False
        assert "not found" in result["error"]

    def test_launch_workspace_no_apps(self):
        """Launching a workspace with no apps should fail."""
        self.mock_memory.get_workspace.return_value = {"name": "empty"}
        self.mock_memory.get_workspace_apps.return_value = []

        result = self.manager.launch_workspace("empty")

        assert result["success"] is False
        assert "no apps" in result["error"]

    @patch("jarvis.workspaces.open_application")
    @patch("jarvis.workspaces.time")
    def test_launch_uses_app_name_as_fallback(self, mock_time, mock_open):
        """If executable_path is empty, should fall back to app_name."""
        self.mock_memory.get_workspace.return_value = {"name": "test"}
        self.mock_memory.get_workspace_apps.return_value = [
            {"app_name": "notepad", "executable_path": None},
        ]
        mock_open.return_value = {"success": True}

        self.manager.launch_workspace("test")

        mock_open.assert_called_once_with("notepad")

    @patch("jarvis.workspaces.get_open_windows")
    def test_capture_snapshot(self, mock_windows):
        """Snapshot should capture filtered windows and save to memory."""
        mock_windows.return_value = [
            {"app": "Code", "title": "main.py", "exe": "C:\\code.exe"},
            {"app": "Chrome", "title": "Google", "exe": "C:\\chrome.exe"},
            {"app": "SearchHost", "title": "", "exe": ""},  # Should be filtered
            {"app": "ShellExperienceHost", "title": "", "exe": ""},  # Filtered
        ]

        result = self.manager.capture_snapshot("coding")

        assert result["success"] is True
        assert result["windows_captured"] == 2
        # Verify snapshot data passed to memory
        saved_snapshot = self.mock_memory.save_workspace_snapshot.call_args[0][1]
        assert len(saved_snapshot["windows"]) == 2
        assert saved_snapshot["windows"][0]["app"] == "Code"

    @patch("jarvis.workspaces.open_application")
    @patch("jarvis.workspaces.time")
    def test_restore_from_snapshot(self, mock_time, mock_open):
        """Restore should open unique apps from the snapshot."""
        self.mock_memory.get_latest_snapshot.return_value = {
            "workspace_name": "coding",
            "snapshot_data": {
                "windows": [
                    {"app": "Code", "title": "main.py", "exe": "C:\\code.exe"},
                    {"app": "Code", "title": "utils.py", "exe": "C:\\code.exe"},
                    {"app": "Chrome", "title": "Google", "exe": "C:\\chrome.exe"},
                ]
            },
        }
        mock_open.return_value = {"success": True}

        result = self.manager.restore_from_snapshot("coding")

        assert result["success"] is True
        assert result["restored"] == 2  # Code + Chrome, not 3
        assert mock_open.call_count == 2

    def test_restore_no_snapshot(self):
        """Restore without a snapshot should return failure."""
        self.mock_memory.get_latest_snapshot.return_value = None

        result = self.manager.restore_from_snapshot("coding")

        assert result["success"] is False
        assert "No snapshot found" in result["error"]

    def test_list_workspaces(self):
        """List should return workspaces with app counts."""
        self.mock_memory.get_all_workspaces.return_value = [
            {"name": "coding", "description": "Dev"},
            {"name": "gaming", "description": "Games"},
        ]
        self.mock_memory.get_workspace_apps.side_effect = [
            [{"app_name": "code"}, {"app_name": "chrome"}],
            [{"app_name": "steam"}],
        ]

        result = self.manager.list_workspaces()

        assert len(result) == 2
        assert result[0]["app_count"] == 2
        assert result[0]["apps"] == ["code", "chrome"]
        assert result[1]["app_count"] == 1

    def test_delete_workspace_success(self):
        """Deleting an existing workspace should succeed."""
        self.mock_memory.get_workspace.return_value = {"name": "coding"}

        result = self.manager.delete_workspace("coding")

        assert result["success"] is True
        self.mock_memory.delete_workspace.assert_called_once_with("coding")

    def test_delete_workspace_not_found(self):
        """Deleting a non-existent workspace should fail."""
        self.mock_memory.get_workspace.return_value = None

        result = self.manager.delete_workspace("unknown")

        assert result["success"] is False
        assert "not found" in result["error"]

    @patch("jarvis.workspaces.open_application")
    @patch("jarvis.workspaces.time")
    def test_activate_study_mode(self, mock_time, mock_open):
        """Activating study mode should create workspace if needed and launch/restore."""
        self.mock_memory.get_workspace.return_value = None
        self.mock_memory.create_workspace.return_value = True
        self.mock_memory.get_latest_snapshot.return_value = None
        self.mock_memory.get_workspace.side_effect = [None, {"name": "study"}]
        self.mock_memory.get_workspace_apps.return_value = [
            {"app_name": "Notepad", "executable_path": "notepad"},
            {"app_name": "Chrome", "executable_path": "chrome"},
        ]
        mock_open.return_value = {"success": True}

        result = self.manager.activate_productivity_mode("study", delay=0.01)
        assert result["success"] is True
        assert result["mode"] == "study"
        assert result["action"] == "launched"
        assert result["focus_session_minutes"] == 25

    @patch("jarvis.workspaces.open_application")
    @patch("jarvis.workspaces.time")
    def test_restore_workspace_with_snapshot(self, mock_time, mock_open):
        """restore_workspace should restore snapshot if one exists."""
        self.mock_memory.get_latest_snapshot.return_value = {
            "workspace_name": "coding",
            "snapshot_data": {
                "windows": [{"app": "Code", "title": "file.py", "exe": "code.exe"}]
            }
        }
        mock_open.return_value = {"success": True}

        result = self.manager.restore_workspace("coding", delay=0.01)
        assert result["success"] is True
        assert result["action"] == "restored"


class TestAppExecutables:
    """Tests for the APP_EXECUTABLES mapping."""

    def test_known_apps_have_executables(self):
        """Common app names should map to executables."""
        assert APP_EXECUTABLES["vscode"] == "code"
        assert APP_EXECUTABLES["vs code"] == "code"
        assert APP_EXECUTABLES["chrome"] == "chrome"
        assert APP_EXECUTABLES["terminal"] == "wt"

    def test_mapping_is_not_empty(self):
        """The mapping should contain entries."""
        assert len(APP_EXECUTABLES) > 5
