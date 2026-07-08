import win32gui
import win32process
import psutil
import threading
import time
from datetime import datetime
from jarvis.memory import Memory
from jarvis.projects import ProjectManager

class ActivityTracker:
    def __init__(self, poll_interval=30):
        self.poll_interval = poll_interval
        self.memory = Memory()
        self.project_manager = ProjectManager()
        self.running = False
        self._thread = None
        self._lock = threading.Lock()
        self._current_app = None
        self._current_title = None
        self._current_project = None
        self._window_start_time = None

    def _get_active_window(self):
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
        if self._current_app and self._window_start_time:
            duration = int(time.time() - self._window_start_time)
            if duration >= self.poll_interval:
                with self._lock:
                    self.memory.log_activity(
                        app_name=self._current_app,
                        window_title=self._current_title,
                        project=self._current_project,
                        duration_sec=duration
                    )
                    # NEW: update project registry
                    self.project_manager.process_activity(
                        app_name=self._current_app,
                        window_title=self._current_title,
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
        self.running = False
        if self._thread:
            self._thread.join(timeout=self.poll_interval + 1)

    def get_status(self):
        if not self.running:
            return {"status": "stopped"}
        return {
            "status": "running",
            "current_app": self._current_app,
            "current_title": self._current_title,
            "current_project": self._current_project,
            "seconds_on_window": int(time.time() - self._window_start_time) if self._window_start_time else 0
        }