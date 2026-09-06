import subprocess
import os
import platform
import psutil
from datetime import datetime
from jarvis.logger import setup_logger

try:
    import win32gui
    import win32process
except ImportError:
    win32gui = None
    win32process = None

action_logger = setup_logger("jarvis.actions")

# ─── Permission System ────────────────────────────────────────────

DANGEROUS_ACTIONS = {
    "delete_files",
    "format_drive",
    "kill_system_process",
    "modify_registry"
}

REQUIRES_CONFIRM = {
    "close_application",
    "run_script",
    "open_url"
}


def requires_permission(action_name, auto_approve=False):
    """
    Check if an action needs user confirmation.
    Returns True if approved, False if denied.
    """
    if action_name in DANGEROUS_ACTIONS:
        print(f"\n[Jarvis] WARNING: '{action_name}' is a dangerous action.")
        confirm = input("Are you sure? Type 'yes' to confirm: ").strip().lower()
        return confirm == "yes"

    if action_name in REQUIRES_CONFIRM and not auto_approve:
        confirm = input(f"\n[Jarvis] Confirm: {action_name}? (y/n): ").strip().lower()
        return confirm in ["y", "yes"]

    return True


# ─── Application Actions ──────────────────────────────────────────

def get_open_windows():
    """Get all currently open windows with their process info."""
    if platform.system() != "Windows" or win32gui is None or win32process is None:
        return []

    windows = []

    def enum_callback(hwnd, extra):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title:
                try:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    process = psutil.Process(pid)
                    windows.append({
                        "hwnd": hwnd,
                        "title": title,
                        "app": process.name().replace(".exe", ""),
                        "pid": pid,
                        "exe": process.exe()
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

    win32gui.EnumWindows(enum_callback, None)
    return windows


def open_application(app_name_or_path, args=None):
    """
    Open an application by name or full path.
    
    Args:
        app_name_or_path: app name (e.g. 'notepad') or full exe path
        args: optional list of arguments
    
    Returns:
        dict with success status and details
    """
    try:
        cmd = [app_name_or_path]
        if args:
            cmd.extend(args)

        process = subprocess.Popen(
            cmd,
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )

        action_logger.info(f"Opened application: {app_name_or_path} (PID: {process.pid})")
        return {
            "success": True,
            "action": "open_application",
            "app": app_name_or_path,
            "pid": process.pid
        }
    except Exception as e:
        action_logger.error(f"Failed to open {app_name_or_path}: {e}")
        return {
            "success": False,
            "action": "open_application",
            "app": app_name_or_path,
            "error": str(e)
        }


def open_file(file_path):
    """Open a file with its default application."""
    try:
        os.startfile(file_path)
        action_logger.info(f"Opened file: {file_path}")
        return {"success": True, "action": "open_file", "path": file_path}
    except Exception as e:
        action_logger.error(f"Failed to open file {file_path}: {e}")
        return {"success": False, "action": "open_file", "path": file_path, "error": str(e)}


def open_folder(folder_path):
    """Open a folder in Windows Explorer."""
    try:
        subprocess.Popen(f'explorer "{folder_path}"', shell=True)
        action_logger.info(f"Opened folder: {folder_path}")
        return {"success": True, "action": "open_folder", "path": folder_path}
    except Exception as e:
        return {"success": False, "action": "open_folder", "error": str(e)}


def open_url(url, browser=None):
    """Open a URL in the default or specified browser."""
    try:
        import webbrowser
        if browser:
            b = webbrowser.get(browser)
            b.open(url)
        else:
            webbrowser.open(url)
        action_logger.info(f"Opened URL: {url}")
        return {"success": True, "action": "open_url", "url": url}
    except Exception as e:
        return {"success": False, "action": "open_url", "error": str(e)}


def get_system_info():
    """Get current system resource usage."""
    try:
        cpu = psutil.cpu_percent(interval=1)
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage('/')

        top_processes = sorted(
            psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent']),
            key=lambda p: p.info.get('cpu_percent', 0) or 0,
            reverse=True
        )[:5]

        return {
            "success": True,
            "cpu_percent": cpu,
            "ram_percent": ram.percent,
            "ram_used_gb": round(ram.used / (1024**3), 2),
            "ram_total_gb": round(ram.total / (1024**3), 2),
            "disk_percent": disk.percent,
            "top_processes": [
                {
                    "name": p.info["name"],
                    "cpu": p.info.get("cpu_percent", 0),
                    "mem": round(p.info.get("memory_percent", 0), 1)
                }
                for p in top_processes
                if p.info.get("name")
            ]
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
