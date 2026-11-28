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
    """Get all currently open windows with their process, geometry, and placement info."""
    if platform.system() != "Windows" or win32gui is None or win32process is None:
        return []

    # Ensure thread is attached to the interactive desktop station
    try:
        import ctypes
        user32 = ctypes.windll.user32
        h_desk = user32.OpenDesktopW("default", 0, False, 0x01FF)
        if h_desk:
            user32.SetThreadDesktop(h_desk)
    except Exception:
        pass

    windows = []

    def enum_callback(hwnd, extra):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title and title.strip():
                try:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    process = psutil.Process(pid)
                    rect = win32gui.GetWindowRect(hwnd)
                    width = rect[2] - rect[0]
                    height = rect[3] - rect[1]
                    if width <= 100 or height <= 100 or title == "Program Manager":
                        return True

                    placement = win32gui.GetWindowPlacement(hwnd)
                    show_cmd = placement[1] if placement else 1
                    # 1 = Normal, 2 = Minimized, 3 = Maximized
                    state = "maximized" if show_cmd == 3 else ("minimized" if show_cmd == 2 else "normal")

                    exe_path = ""
                    try:
                        exe_path = process.exe()
                    except (psutil.AccessDenied, psutil.NoSuchProcess):
                        pass

                    cmdline_args = []
                    try:
                        cmdline = process.cmdline()
                        if len(cmdline) > 1:
                            cmdline_args = [arg for arg in cmdline[1:] if not arg.startswith("--type=")]
                    except (psutil.AccessDenied, psutil.NoSuchProcess):
                        pass

                    cwd_path = ""
                    try:
                        cwd_path = process.cwd()
                    except (psutil.AccessDenied, psutil.NoSuchProcess):
                        pass

                    mon_dev = ""
                    mon_rect = []
                    try:
                        from omega.computer.windows import get_window_monitor
                        mon_data = get_window_monitor(hwnd)
                        if mon_data:
                            mon_dev = mon_data.get("device", "")
                            mon_rect = mon_data.get("monitor_rect", [])
                    except Exception:
                        pass

                    windows.append({
                        "hwnd": hwnd,
                        "title": title.strip(),
                        "app": process.name().replace(".exe", ""),
                        "pid": pid,
                        "exe": exe_path,
                        "rect": list(rect),  # [left, top, right, bottom]
                        "width": width,
                        "height": height,
                        "state": state,
                        "args": cmdline_args,
                        "cwd": cwd_path,
                        "monitor": mon_dev,
                        "monitor_rect": mon_rect,
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        return True

    try:
        win32gui.EnumWindows(enum_callback, None)
    except Exception as e:
        action_logger.debug(f"EnumWindows error or non-interactive session: {e}")

    # Fallback for non-interactive desktop or background service environments
    if not windows:
        exclude_names = {
            "svchost", "conhost", "runtimebroker", "taskhostw", "explorer",
            "powershell", "cmd", "python", "git", "node", "searchhost",
            "textinputhost", "shellexperiencehost", "systemsettings",
            "esbuild", "cowork-svc", "warp-svc", "nvcontainer", "nvidia web helper",
            "nahimicnotifsys", "browserhost", "uihost", "wslrelay", "openconsole",
            "filecoauth", "onedrive", "vctip", "microsoftstartfeedprovider", "widgetboard"
        }
        seen = set()
        for p in psutil.process_iter(["name", "exe", "pid"]):
            try:
                name = (p.info.get("name") or "").replace(".exe", "")
                exe = p.info.get("exe") or ""
                if not name or name.lower() in exclude_names or name.lower() in seen:
                    continue
                exe_lower = exe.lower()
                if "program files" in exe_lower or "\\users\\" in exe_lower or "\\windowsapps\\" in exe_lower:
                    seen.add(name.lower())
                    windows.append({
                        "hwnd": None,
                        "title": name,
                        "app": name,
                        "pid": p.info.get("pid"),
                        "exe": exe,
                        "rect": [100, 100, 1200, 800],
                        "width": 1100,
                        "height": 700,
                        "state": "normal",
                    })
            except Exception:
                continue

    return windows


def resolve_application_target(app_name_or_path: str):
    """
    Resolve application name or target into a valid, launchable Windows target.
    Checks file existence, Windows registry App Paths, StartApps, and PATH.
    """
    if not app_name_or_path:
        return {"valid": False, "target": "", "error": "No application specified"}

    clean = str(app_name_or_path).strip().strip('"\'')
    if not clean:
        return {"valid": False, "target": "", "error": "Empty target specified"}

    # 1. Shell folder or UWP protocol
    if clean.startswith("shell:"):
        return {"valid": True, "target": clean, "type": "shell"}

    # 2. Existing path on disk
    if os.path.exists(clean):
        norm = os.path.normpath(clean)
        return {"valid": True, "target": norm, "type": "file"}

    # 3. Known common application aliases
    app_lower = clean.lower().replace(".exe", "")
    known_aliases = {
        "vs code": "code",
        "vscode": "code",
        "visual studio code": "code",
        "terminal": "wt",
        "windows terminal": "wt",
        "windowsterminal": "wt",
        "antigravity ide": "shell:appsFolder\\Google.AntigravityIDE",
        "antigravity": "shell:appsFolder\\Google.Antigravity",
        "chatgpt": "shell:appsFolder\\OpenAI.Codex_2p2nqsd0c76g0!App",
    }
    alias_target = known_aliases.get(app_lower)
    if alias_target:
        if alias_target.startswith("shell:") or os.path.exists(alias_target):
            return {"valid": True, "target": alias_target, "type": "alias"}
        clean = alias_target

    # 4. Check system PATH
    import shutil
    which_path = shutil.which(clean)
    if which_path and os.path.exists(which_path):
        return {"valid": True, "target": which_path, "type": "path"}

    # 5. Check Windows Registry App Paths (e.g. chrome.exe, brave.exe, notepad.exe)
    if platform.system() == "Windows":
        try:
            import winreg
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                for sub in [
                    f"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{clean}.exe",
                    f"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{clean}",
                ]:
                    try:
                        with winreg.OpenKey(root, sub) as key:
                            val, _ = winreg.QueryValueEx(key, "")
                            if val and os.path.exists(val):
                                return {"valid": True, "target": os.path.normpath(val), "type": "registry"}
                    except Exception:
                        pass
        except Exception:
            pass

    return {"valid": False, "target": clean, "error": f"Launch target '{clean}' unavailable"}


def open_application(app_name_or_path, args=None, cwd=None):
    """
    Open an application by name or full path using safe Windows process mechanisms.
    Validates the target, handles UWP/Shell targets, and captures launch errors.
    """
    try:
        resolved = resolve_application_target(app_name_or_path)
        if not resolved.get("valid"):
            err_msg = resolved.get("error", f"Launch target '{app_name_or_path}' unavailable")
            action_logger.warning(f"Failed to resolve {app_name_or_path}: {err_msg}")
            return {
                "success": False,
                "action": "open_application",
                "app": app_name_or_path,
                "error": err_msg,
            }

        target = resolved["target"]

        # 1. Shell / UWP protocol targets (e.g. shell:appsFolder\...)
        if target.startswith("shell:"):
            try:
                os.startfile(target)
                action_logger.info(f"Opened UWP/Shell application: {target}")
                return {
                    "success": True,
                    "action": "open_application",
                    "app": app_name_or_path,
                    "target": target,
                    "method": "startfile",
                }
            except Exception as e:
                action_logger.error(f"os.startfile failed for {target}: {e}")

        # 2. Executables on disk or on PATH
        cmd = [target]
        if args:
            if isinstance(args, str):
                import shlex
                cmd.extend(shlex.split(args))
            else:
                cmd.extend(list(args))

        clean_cwd = cwd if (cwd and os.path.isdir(cwd)) else None

        process = subprocess.Popen(
            cmd,
            cwd=clean_cwd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
        )

        action_logger.info(f"Opened application: {app_name_or_path} (PID: {process.pid})")
        return {
            "success": True,
            "action": "open_application",
            "app": app_name_or_path,
            "target": target,
            "pid": process.pid,
        }
    except Exception as e:
        # Fallback to os.startfile if subprocess fails
        if platform.system() == "Windows" and os.path.exists(target):
            try:
                os.startfile(target)
                return {
                    "success": True,
                    "action": "open_application",
                    "app": app_name_or_path,
                    "target": target,
                    "method": "startfile",
                }
            except Exception:
                pass
        action_logger.error(f"Failed to open {app_name_or_path}: {e}")
        return {
            "success": False,
            "action": "open_application",
            "app": app_name_or_path,
            "error": str(e),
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
