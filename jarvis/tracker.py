import platform
import psutil
import threading
import time
from datetime import datetime
from jarvis.memory import Memory
from jarvis.projects import ProjectManager
from jarvis.privacy import PrivacyManager

try:
    import win32gui
    import win32process
except ImportError:
    win32gui = None
    win32process = None

class ActivityTracker:
    """Tracks the user's active window and logs activity to memory."""

    def __init__(self, poll_interval=30):
        self.poll_interval = poll_interval
        self.is_supported = (
            platform.system() == "Windows"
            and win32gui is not None
            and win32process is not None
        )
        self.memory = Memory()
        self.project_manager = ProjectManager()
        self.privacy = PrivacyManager()
        self.running = False
        self._thread = None
        self._lock = threading.Lock()
        self._current_app = None
        self._current_title = None
        self._current_project = None
        self._window_start_time = None

    def _get_active_window(self):
        """Get the currently focused window's app name and title."""
        if not self.is_supported:
            return None, None

        try:
            hwnd = win32gui.GetForegroundWindow()
            window_title = win32gui.GetWindowText(hwnd)
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            process = psutil.Process(pid)
            app_name = process.name().replace(".exe", "")
            return app_name, window_title
        except Exception:
            return None, None

    def _infer_project(self, app_name, window_title):
        """Attempt to infer the project name from the window title."""
        if not window_title:
            return None

        if app_name in ["Code", "code"]:
            parts = window_title.split(" - ")
            if len(parts) >= 3:
                return parts[-2].strip()
            elif len(parts) == 2:
                return parts[-1].strip()

        if app_name in ["WindowsTerminal", "powershell", "cmd"]:
            parts = window_title.split(" - ")
            if len(parts) >= 2:
                return parts[-1].strip()

        return None

    def _log_current_window(self):
        """Log the current window activity, respecting privacy settings."""
        if self._current_app and self._window_start_time:
            duration = int(time.time() - self._window_start_time)
            if duration >= self.poll_interval:
                # Check privacy settings before logging
                should_log, redacted_title = self.privacy.should_track(
                    self._current_app, self._current_title
                )

                if not should_log:
                    return  # Skip excluded apps entirely

                # Use redacted title if privacy flagged it
                title_to_log = redacted_title if redacted_title else self._current_title

                with self._lock:
                    self.memory.log_activity(
                        app_name=self._current_app,
                        window_title=title_to_log,
                        project=self._current_project,
                        duration_sec=duration
                    )
                    # Update project registry
                    self.project_manager.process_activity(
                        app_name=self._current_app,
                        window_title=title_to_log,
                        project_name=self._current_project,
                        duration_sec=duration
                    )

    def _poll_loop(self):
        print("[Tracker] Started monitoring activity.")
        while self.running:
            app_name, window_title = self._get_active_window()
            if app_name:
                if app_name != self._current_app or window_title != self._current_title:
                    self._log_current_window()
                    self._current_app = app_name
                    self._current_title = window_title
                    self._current_project = self._infer_project(app_name, window_title)
                    self._window_start_time = time.time()
            time.sleep(self.poll_interval)
        self._log_current_window()
        print("[Tracker] Stopped.")

    def start(self):
        """Start tracking if native Windows window APIs are available."""
        if not self.is_supported:
            print("[Tracker] Native Windows tracking unavailable on this platform.")
            return

        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(
            target=self._poll_loop,
            daemon=True,
            name="JarvisTracker"
        )
        self._thread.start()

    def stop(self):
        """Stop tracking and flush the current window entry."""
        self.running = False
        if self._thread:
            self._thread.join(timeout=self.poll_interval + 1)

    def get_status(self):
        """Return current tracker status and active window details."""
        if not self.is_supported:
            return {"status": "unsupported", "platform": platform.system()}

        if not self.running:
            return {"status": "stopped"}
        return {
            "status": "running",
            "current_app": self._current_app,
            "current_title": self._current_title,
            "current_project": self._current_project,
            "seconds_on_window": int(time.time() - self._window_start_time) if self._window_start_time else 0
        }
