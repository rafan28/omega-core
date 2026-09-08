"""
Tests for the Jarvis action functions.

Tests application launching, file/URL opening, system info retrieval,
window enumeration, and the permission system with mocked OS dependencies.
"""

import pytest
from unittest.mock import patch, MagicMock


class TestOpenApplication:
    """Tests for open_application()."""

    @patch("jarvis.actions.subprocess.Popen")
    def test_open_success(self, mock_popen):
        """Successful app open should return success with PID."""
        mock_process = MagicMock()
        mock_process.pid = 1234
        mock_popen.return_value = mock_process

        from jarvis.actions import open_application
        result = open_application("notepad")

        assert result["success"] is True
        assert result["app"] == "notepad"
        assert result["pid"] == 1234
        mock_popen.assert_called_once()

    @patch("jarvis.actions.subprocess.Popen")
    def test_open_with_args(self, mock_popen):
        """App launch with args should pass them to Popen."""
        mock_process = MagicMock()
        mock_process.pid = 5678
        mock_popen.return_value = mock_process

        from jarvis.actions import open_application
        result = open_application("code", args=["C:\\projects\\jarvis"])

        assert result["success"] is True
        # The command should include the args
        call_args = mock_popen.call_args[0][0]
        assert "code" in call_args
        assert "C:\\projects\\jarvis" in call_args

    @patch("jarvis.actions.subprocess.Popen")
    def test_open_failure(self, mock_popen):
        """Failed app open should return error details."""
        mock_popen.side_effect = FileNotFoundError("Not found")

        from jarvis.actions import open_application
        result = open_application("nonexistent_app")

        assert result["success"] is False
        assert "error" in result
        assert "Not found" in result["error"]


class TestOpenFile:
    """Tests for open_file()."""

    @patch("jarvis.actions.os.startfile")
    def test_open_file_success(self, mock_startfile):
        """Opening a file should call os.startfile."""
        from jarvis.actions import open_file
        result = open_file("C:\\test\\readme.md")

        assert result["success"] is True
        assert result["path"] == "C:\\test\\readme.md"
        mock_startfile.assert_called_once_with("C:\\test\\readme.md")

    @patch("jarvis.actions.os.startfile")
    def test_open_file_failure(self, mock_startfile):
        """Failed file open should return error."""
        mock_startfile.side_effect = FileNotFoundError("File not found")

        from jarvis.actions import open_file
        result = open_file("C:\\nonexistent\\file.txt")

        assert result["success"] is False
        assert "error" in result


class TestOpenFolder:
    """Tests for open_folder()."""

    @patch("jarvis.actions.subprocess.Popen")
    def test_open_folder_success(self, mock_popen):
        """Opening a folder should launch explorer."""
        from jarvis.actions import open_folder
        result = open_folder("C:\\Users\\Test")

        assert result["success"] is True
        assert result["path"] == "C:\\Users\\Test"
        mock_popen.assert_called_once()

    @patch("jarvis.actions.subprocess.Popen")
    def test_open_folder_failure(self, mock_popen):
        """Failed folder open should return error."""
        mock_popen.side_effect = Exception("Explorer failed")

        from jarvis.actions import open_folder
        result = open_folder("C:\\bad\\path")

        assert result["success"] is False


class TestOpenUrl:
    """Tests for open_url()."""

    @patch("webbrowser.open")
    def test_open_url_default_browser(self, mock_open):
        """Opening a URL should use webbrowser.open."""
        from jarvis.actions import open_url
        result = open_url("https://github.com")

        assert result["success"] is True
        assert result["url"] == "https://github.com"
        mock_open.assert_called_once_with("https://github.com")

    @patch("webbrowser.get")
    def test_open_url_specific_browser(self, mock_get):
        """Specifying a browser should use webbrowser.get()."""
        mock_browser = MagicMock()
        mock_get.return_value = mock_browser

        from jarvis.actions import open_url
        result = open_url("https://github.com", browser="chrome")

        assert result["success"] is True
        mock_get.assert_called_once_with("chrome")
        mock_browser.open.assert_called_once_with("https://github.com")

    @patch("webbrowser.open")
    def test_open_url_failure(self, mock_open):
        """Failed URL open should return error."""
        mock_open.side_effect = Exception("Browser error")

        from jarvis.actions import open_url
        result = open_url("https://broken.invalid")

        assert result["success"] is False


class TestGetSystemInfo:
    """Tests for get_system_info()."""

    @patch("jarvis.actions.psutil.process_iter")
    @patch("jarvis.actions.psutil.disk_usage")
    @patch("jarvis.actions.psutil.virtual_memory")
    @patch("jarvis.actions.psutil.cpu_percent")
    def test_system_info_success(
        self, mock_cpu, mock_ram, mock_disk, mock_procs
    ):
        """System info should return CPU, RAM, disk stats."""
        mock_cpu.return_value = 35.0
        mock_ram.return_value = MagicMock(
            percent=60.0,
            used=8 * (1024**3),  # 8 GB
            total=16 * (1024**3),  # 16 GB
        )
        mock_disk.return_value = MagicMock(percent=55.0)

        # Mock process iterator
        mock_proc = MagicMock()
        mock_proc.info = {
            "pid": 1,
            "name": "python",
            "cpu_percent": 10.0,
            "memory_percent": 5.5,
        }
        mock_procs.return_value = [mock_proc]

        from jarvis.actions import get_system_info
        result = get_system_info()

        assert result["success"] is True
        assert result["cpu_percent"] == 35.0
        assert result["ram_percent"] == 60.0
        assert result["ram_used_gb"] == 8.0
        assert result["ram_total_gb"] == 16.0
        assert result["disk_percent"] == 55.0
        assert len(result["top_processes"]) >= 1

    @patch("jarvis.actions.psutil.cpu_percent")
    def test_system_info_failure(self, mock_cpu):
        """System info errors should return failure."""
        mock_cpu.side_effect = Exception("psutil error")

        from jarvis.actions import get_system_info
        result = get_system_info()

        assert result["success"] is False
        assert "error" in result


class TestGetOpenWindows:
    """Tests for get_open_windows()."""

    @patch("jarvis.actions.psutil.Process")
    @patch("jarvis.actions.win32process.GetWindowThreadProcessId")
    @patch("jarvis.actions.win32gui.GetWindowText")
    @patch("jarvis.actions.win32gui.IsWindowVisible")
    @patch("jarvis.actions.win32gui.EnumWindows")
    def test_get_open_windows(
        self, mock_enum, mock_visible, mock_text, mock_pid, mock_process
    ):
        """Should enumerate visible windows with process info."""
        # Simulate EnumWindows calling the callback with two hwnds
        def fake_enum(callback, extra):
            callback(100, extra)
            callback(200, extra)

        mock_enum.side_effect = fake_enum
        mock_visible.return_value = True
        mock_text.side_effect = ["VS Code", "Chrome"]
        mock_pid.side_effect = [(0, 1000), (0, 2000)]

        proc1 = MagicMock()
        proc1.name.return_value = "code.exe"
        proc1.exe.return_value = "C:\\code.exe"
        proc2 = MagicMock()
        proc2.name.return_value = "chrome.exe"
        proc2.exe.return_value = "C:\\chrome.exe"
        mock_process.side_effect = [proc1, proc2]

        from jarvis.actions import get_open_windows
        windows = get_open_windows()

        assert len(windows) == 2
        assert windows[0]["title"] == "VS Code"
        assert windows[0]["app"] == "code"
        assert windows[1]["app"] == "chrome"

    @patch("jarvis.actions.win32gui.EnumWindows")
    def test_get_open_windows_empty(self, mock_enum):
        """No visible windows should return empty list."""
        mock_enum.side_effect = lambda cb, extra: None

        from jarvis.actions import get_open_windows
        windows = get_open_windows()

        assert windows == []

    @patch("jarvis.actions.platform.system", return_value="Linux")
    def test_get_open_windows_non_windows(self, mock_system):
        """Should return empty list on non-Windows platforms."""
        from jarvis.actions import get_open_windows
        windows = get_open_windows()
        assert windows == []



class TestPermissionSystem:
    """Tests for the permission/confirmation system."""

    def test_safe_action_auto_approved(self):
        """Safe actions should be auto-approved."""
        from jarvis.actions import requires_permission
        assert requires_permission("open_application") is True

    @patch("builtins.input", return_value="yes")
    def test_dangerous_action_confirmed(self, mock_input):
        """Dangerous actions should prompt and accept 'yes'."""
        from jarvis.actions import requires_permission
        assert requires_permission("delete_files") is True

    @patch("builtins.input", return_value="no")
    def test_dangerous_action_denied(self, mock_input):
        """Dangerous actions should be denied on non-'yes' input."""
        from jarvis.actions import requires_permission
        assert requires_permission("delete_files") is False

    @patch("builtins.input", return_value="y")
    def test_confirm_action_approved(self, mock_input):
        """Actions requiring confirmation should accept 'y'."""
        from jarvis.actions import requires_permission
        assert requires_permission("open_url") is True

    def test_confirm_action_auto_approve(self):
        """Confirm actions should skip prompt when auto_approve=True."""
        from jarvis.actions import requires_permission
        assert requires_permission("open_url", auto_approve=True) is True
