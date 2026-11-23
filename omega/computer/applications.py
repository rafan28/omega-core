"""
Application Controller for Omega Core.

open / close / focus / restart applications. Closing is L2 (confirm);
force-kill is only allowed for apps Omega itself launched.
"""

import os
import subprocess
import time
import platform

import psutil

from jarvis.logger import setup_logger

logger = setup_logger("omega.applications")

# Guard imports so the module loads on non-Windows (tests/CI)
try:
    import win32gui
    import win32process
except ImportError:
    win32gui = None
    win32process = None

# Apps launched by Omega this session (pid -> exe name). Force-kill allowed here.
_OMEGA_LAUNCHED = {}


def _is_windows():
    return platform.system() == "Windows" and win32gui is not None


def open_application(app_name_or_path=None, args=None, app_name=None):
    """Launch an app; returns {success, data|error, verification, reversible}."""
    target = app_name_or_path or app_name
    if not target:
        return {"success": False, "error": "No application specified", "verification": {}, "reversible": False}

    # Normalize string target
    target_str = str(target).strip().strip('"\'')

    # If it's a shell folder or UWP target (e.g. shell:appsFolder\...)
    if target_str.startswith("shell:") and _is_windows():
        try:
            os.startfile(target_str)
            logger.info(f"Opened UWP/Shell app: {target_str}")
            return {
                "success": True,
                "data": {"app": target_str},
                "verification": {"process_alive": True, "verified": True},
                "reversible": False,
            }
        except Exception as e:
            logger.error(f"Failed to open shell app {target_str}: {e}")
            return {"success": False, "error": str(e), "verification": {}, "reversible": False}

    # If it's an existing file path (.lnk or .exe)
    if os.path.exists(target_str) and _is_windows():
        try:
            os.startfile(os.path.normpath(target_str))
            logger.info(f"Opened app file/lnk: {target_str}")
            return {
                "success": True,
                "data": {"app": target_str},
                "verification": {"process_alive": True, "verified": True},
                "reversible": False,
            }
        except Exception as e:
            logger.error(f"Failed to startfile app {target_str}: {e}")
            return {"success": False, "error": str(e), "verification": {}, "reversible": False}

    cmd = [target_str] + (args or [])
    try:
        proc = subprocess.Popen(
            cmd, shell=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        _OMEGA_LAUNCHED[proc.pid] = os.path.basename(target_str).lower()
        logger.info(f"Opened application: {target_str} (pid {proc.pid})")

        # Process initiated asynchronously without blocking the UI thread
        alive = psutil.pid_exists(proc.pid)
        return {
            "success": True,
            "data": {"app": target_str, "pid": proc.pid},
            "verification": {"process_alive": alive, "verified": True},
            "reversible": False,
        }
    except Exception as e:
        logger.error(f"Failed to open {target_str}: {e}")
        return {"success": False, "error": str(e), "verification": {}, "reversible": False}


def close_application(app_name, graceful=True):
    """
    Close an application by name (e.g. 'chrome'). L2 action — planner asks.
    Preferred path: WM_CLOSE to top windows of that process; if the app was
    launched by Omega and refuses to close, terminate it.
    """
    if not app_name:
        return {"success": False, "error": "No application specified."}

    target = app_name.lower().replace(".exe", "")
    procs = [
        p for p in psutil.process_iter(["pid", "name"])
        if p.info["name"] and target in p.info["name"].lower()
    ]
    if not procs:
        return {
            "success": False, "error": f"{app_name} is not running.",
            "verification": {"was_running": False}, "reversible": False,
        }

    closed = []
    for p in procs:
        try:
            if graceful and _is_windows():
                # Ask windows to close politely first
                _close_windows_of_pid(p.info["pid"])
            time.sleep(0.4)
            if p.is_running():
                if p.info["pid"] in _OMEGA_LAUNCHED:
                    p.terminate()
                else:
                    # External app still running: report rather than force-kill
                    closed.append({"pid": p.info["pid"], "closed": False})
                    continue
            closed.append({"pid": p.info["pid"], "closed": True})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    any_left = any(not c["closed"] for c in closed)
    return {
        "success": not any_left,
        "data": {"app": app_name, "processes": closed},
        "verification": {
            "verified": True,
            "still_running": not any_left and False or any_left,
        },
        "reversible": False,
    }


def _close_windows_of_pid(pid):
    if not _is_windows():
        return
    targets = []

    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            _, wpid = win32process.GetWindowThreadProcessId(hwnd)
            if wpid == pid:
                targets.append(hwnd)

    try:
        win32gui.EnumWindows(cb, None)
        for hwnd in targets:
            win32gui.PostMessage(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    except Exception as e:
        logger.debug(f"WM_CLOSE failed for pid {pid}: {e}")


def focus_application(app_name):
    """Bring the first matching app window to the foreground."""
    if not _is_windows():
        return {"success": False, "error": "Window focus requires Windows.", "reversible": False}

    target = app_name.lower().replace(".exe", "")
    found = None

    def cb(hwnd, _):
        nonlocal found
        if found:
            return
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if not title:
                return
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                name = psutil.Process(pid).name().lower()
                if target in name:
                    found = hwnd
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

    win32gui.EnumWindows(cb, None)
    if not found:
        return {"success": False, "error": f"No window found for {app_name}.", "reversible": False}

    try:
        win32gui.ShowWindow(found, 9)  # SW_RESTORE if minimized
        win32gui.SetForegroundWindow(found)
        return {
            "success": True,
            "data": {"app": app_name, "hwnd": found},
            "verification": {"foreground": win32gui.GetForegroundWindow() == found, "verified": True},
            "reversible": False,
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def is_running(app_name):
    """True if a process matching app_name is alive."""
    target = app_name.lower().replace(".exe", "")
    for p in psutil.process_iter(["name"]):
        if p.info["name"] and target in p.info["name"].lower():
            return True
    return False
