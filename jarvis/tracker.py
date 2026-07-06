import win32gui
import win32process
import psutil
import threading
import time
import os
from datetime import datetime
from jarvis.memory import Memory

class ActivityTracker:
    def __init__(self, poll_interval=5):
        self.poll_interval = poll_interval  # seconds between checks
        self.memory = Memory()
        self.running = False
        self._thread = None
        self._lock = threading.Lock()  # prevents simultaneous DB writes

        # Track current window to measure duration
        self._current_app = None
        self._current_title = None
        self._current_project = None
        self._window_start_time = None

    def _get_active_window(self):
        """Get the currently focused window's app name and title."""
        try:
            hwnd = win32gui.GetForegroundWindow()
            window_title = win32gui.GetWindowText(hwnd)

            # Get the process ID from the window handle
            _, pid = win32process.GetWindowThreadProcessId(hwnd)

            # Get the process name from the PID
            process = psutil.Process(pid)
            app_name = process.name().replace(".exe", "")

            return app_name, window_title
        except Exception:
            return None, None

    def _infer_project(self, app_name, window_title):
        if not window_title:
            return None

        if app_name in ["Code", "code"]:
            parts = window_title.split(" - ")
            # title format: "file.py - project - Visual Studio Code"
            # we want the second to last part, not the last
            if len(parts) >= 3:
                return parts[-2].strip()
            elif len(parts) == 2:
                return parts[-1].strip()

        if app_name in ["WindowsTerminal",             "powershell", "cmd"]:
            parts = window_title.split(" - ")
            if len(parts) >= 2:
                return parts[-1].strip()

        return None

    def _log_current_window(self):
        """Log the current window with its duration and switch to new one."""
        if self._current_app and self._window_start_time:
            duration = int(time.time() - self._window_start_time)
            if duration >= self.poll_interval:  # only log if spent meaningful time
                with self._lock:
                    self.memory.log_activity(
                        app_name=self._current_app,
                        window_title=self._current_title,
                        project=self._current_project,
                        duration_sec=duration
                    )

    def _poll_loop(self):
        """Main polling loop. Runs in background thread."""
        print("[Tracker] Started monitoring activity.")

        while self.running:
            app_name, window_title = self._get_active_window()

            if app_name:
                # Has the window changed?
                if app_name != self._current_app or window_title != self._current_title:
                    # Log the previous window before switching
                    self._log_current_window()

                    # Start tracking the new window
                    self._current_app = app_name
                    self._current_title = window_title
                    self._current_project = self._infer_project(app_name, window_title)
                    self._window_start_time = time.time()

            time.sleep(self.poll_interval)

        # Log the final window when tracker stops
        self._log_current_window()
        print("[Tracker] Stopped.")

    def start(self):
        """Start the background tracking thread."""
        if self.running:
            print("[Tracker] Already running.")
            return

        self.running = True
        self._thread = threading.Thread(
            target=self._poll_loop,
            daemon=True,  # thread dies when main program exits
            name="JarvisTracker"
        )
        self._thread.start()

    def stop(self):
        """Stop the tracker gracefully."""
        self.running = False
        if self._thread:
            self._thread.join(timeout=self.poll_interval + 1)

    def get_status(self):
        """Return what's currently being tracked."""
        if not self.running:
            return {"status": "stopped"}
        return {
            "status": "running",
            "current_app": self._current_app,
            "current_title": self._current_title,
            "current_project": self._current_project,
            "seconds_on_window": int(time.time() - self._window_start_time) if self._window_start_time else 0
        }