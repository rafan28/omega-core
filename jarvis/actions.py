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
                            cmdline_args = sanitize_launch_args(exe_path or process.name(), cmdline[1:])
                    except (psutil.AccessDenied, psutil.NoSuchProcess):
                        pass

                    cwd_path = ""
                    try:
                        cwd_path = sanitize_launch_cwd(exe_path or process.name(), process.cwd()) or ""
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


_INTERNAL_TRANSIENT_EXACT = {
    "--os-upgraded-session",
    "--no-startup-window",
    "--silent-launch",
    "--background",
    "--background-mode",
    "--enable-crashpad",
    "--no-sandbox",
    "--disable-gpu-sandbox",
    "--flag-switches-begin",
    "--flag-switches-end",
    "--enable-logging",
    "--wait",
    "-silent",
    "--start-minimized",
}

_INTERNAL_TRANSIENT_PREFIXES = (
    "--type=",
    "--mojo-platform-channel-handle=",
    "--field-trial-handle=",
    "--variations-seed-version",
    "--metrics-recording-only",
    "--original-process-start-time=",
    "--crashpad-handler",
    "--prefetch:",
    "/prefetch:",
    "--source-shortcut=",
)


def sanitize_launch_args(app_or_exe, args):
    """
    Remove transient Windows/Chromium/Electron startup flags that suppress window
    creation (e.g. '--os-upgraded-session', '--no-startup-window') or break relaunches.
    Preserves intentional user arguments such as folders, files, profiles, or URLs.
    """
    if not args:
        return []
    if isinstance(args, str):
        import shlex
        try:
            tokens = shlex.split(args, posix=False)
            tokens = [t.strip('"') if (t.startswith('"') and t.endswith('"')) else t for t in tokens]
        except Exception:
            tokens = args.split()
    elif isinstance(args, (list, tuple)):
        tokens = [str(a) for a in args if a is not None and str(a).strip()]
    else:
        return []

    cleaned = []
    for tok in tokens:
        low = tok.strip().lower()
        if not low:
            continue
        if low in _INTERNAL_TRANSIENT_EXACT:
            continue
        if any(low.startswith(pref) for pref in _INTERNAL_TRANSIENT_PREFIXES):
            continue
        cleaned.append(tok.strip())
    return cleaned


def sanitize_launch_cwd(app_or_exe, cwd):
    """
    Filter out nonexistent working directories and internal versioned app subfolders
    (e.g., 'Edge\\Application\\158.0.4370.61' or System32) that break after app updates.
    """
    if not cwd or not isinstance(cwd, str):
        return None
    clean = cwd.strip().strip('"')
    if not clean or not os.path.isdir(clean):
        return None

    low_cwd = os.path.normpath(clean).lower()
    low_exe = os.path.normpath(str(app_or_exe or "")).lower()

    # Do not lock cwd to System32 or a Chromium/Electron versioned subfolder
    if low_cwd.endswith("\\system32") or low_cwd.endswith("\\syswow64"):
        return None
    if low_exe and os.path.dirname(low_exe):
        exe_dir = os.path.dirname(low_exe)
        if low_cwd.startswith(exe_dir + "\\"):
            return None
    return clean


def _resolve_shortcut_lnk(lnk_path):
    """Resolve Windows .lnk shortcut target, args, and working directory."""
    if platform.system() != "Windows" or not lnk_path.lower().endswith(".lnk"):
        return None
    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        sc = shell.CreateShortcut(lnk_path)
        target = (sc.TargetPath or "").strip()
        if target and os.path.exists(target):
            return {
                "target": os.path.normpath(target),
                "args": (sc.Arguments or "").strip(),
                "cwd": (sc.WorkingDirectory or "").strip(),
            }
    except Exception:
        pass
    return None


def resolve_application_target(app_name_or_path: str):
    """
    Resolve application name or target into a valid, launchable Windows target.
    Checks file existence, .lnk shortcuts, aliases, PATH, Windows registry App Paths,
    and standard Windows install directories.
    """
    if not app_name_or_path:
        return {"valid": False, "target": "", "error": "No application specified"}

    clean = str(app_name_or_path).strip().strip('"\'')
    if not clean:
        return {"valid": False, "target": "", "error": "Empty target specified"}

    # 1. Shell folder or UWP protocol
    if clean.startswith("shell:"):
        return {"valid": True, "target": clean, "type": "shell"}

    # 2. Existing path on disk (including .lnk shortcut resolution)
    if os.path.exists(clean):
        norm = os.path.normpath(clean)
        if norm.lower().endswith(".lnk"):
            sc = _resolve_shortcut_lnk(norm)
            if sc:
                return {
                    "valid": True,
                    "target": sc["target"],
                    "shortcut_args": sc["args"],
                    "shortcut_cwd": sc["cwd"],
                    "type": "shortcut",
                }
        return {"valid": True, "target": norm, "type": "file"}

    # 3. Known common application aliases
    app_lower = clean.lower().replace(".exe", "").strip()
    known_aliases = {
        "vs code": "code",
        "vscode": "code",
        "visual studio code": "code",
        "terminal": "wt",
        "windows terminal": "wt",
        "windowsterminal": "wt",
        "chrome": "chrome",
        "google chrome": "chrome",
        "edge": "msedge",
        "microsoft edge": "msedge",
        "brave": "brave",
        "firefox": "firefox",
        "discord": "discord",
        "spotify": "spotify",
        "notepad": "notepad",
        "explorer": "explorer",
        "file explorer": "explorer",
        "steam": "steam",
        "obsidian": "obsidian",
        "calculator": "calc.exe",
        "calc": "calc.exe",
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
    which_path = shutil.which(clean) or shutil.which(f"{clean}.exe")
    if which_path and os.path.exists(which_path):
        return {"valid": True, "target": which_path, "type": "path"}

    # 5. Check Windows Registry App Paths & common install locations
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
                            if val:
                                val = str(val).strip().strip('"')
                                if os.path.exists(val):
                                    return {"valid": True, "target": os.path.normpath(val), "type": "registry"}
                    except Exception:
                        pass
        except Exception:
            pass

        base_name = clean[:-4] if clean.lower().endswith(".exe") else clean
        common_candidates = [
            os.path.expandvars(rf"%LOCALAPPDATA%\Programs\Microsoft VS Code\{base_name}.exe"),
            os.path.expandvars(rf"%LOCALAPPDATA%\Microsoft\WindowsApps\{base_name}.exe"),
            os.path.expandvars(rf"%ProgramFiles%\Google\Chrome\Application\{base_name}.exe"),
            os.path.expandvars(rf"%ProgramFiles(x86)%\Google\Chrome\Application\{base_name}.exe"),
            os.path.expandvars(rf"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\{base_name}.exe"),
            os.path.expandvars(rf"%ProgramFiles(x86)%\Microsoft\Edge\Application\{base_name}.exe"),
            os.path.expandvars(rf"%ProgramFiles%\Microsoft\Edge\Application\{base_name}.exe"),
            os.path.expandvars(rf"%ProgramFiles(x86)%\Steam\{base_name}.exe"),
            os.path.expandvars(rf"%ProgramFiles%\Steam\{base_name}.exe"),
            os.path.expandvars(rf"%APPDATA%\Spotify\{base_name}.exe"),
            os.path.expandvars(rf"%LOCALAPPDATA%\Discord\Update.exe"),
            os.path.expandvars(rf"%WINDIR%\System32\{base_name}.exe"),
            os.path.expandvars(rf"%WINDIR%\{base_name}.exe"),
        ]
        for cand in common_candidates:
            if os.path.exists(cand):
                return {"valid": True, "target": os.path.normpath(cand), "type": "common_path"}

    return {"valid": False, "target": clean, "error": f"Launch target '{clean}' unavailable"}


def open_application(app_name_or_path, args=None, cwd=None):
    """
    Open an application by name or full path using safe Windows process mechanisms.
    Validates the target, sanitizes transient startup flags, breaks away from
    parent job objects so launched apps outlive Omega, and captures launch errors.
    """
    target = ""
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
                return {
                    "success": False,
                    "action": "open_application",
                    "app": app_name_or_path,
                    "error": str(e),
                }

        # 2. Executables on disk or on PATH (sanitizing transient OS/browser flags)
        effective_args = sanitize_launch_args(target, args)
        if not effective_args and resolved.get("shortcut_args"):
            effective_args = sanitize_launch_args(target, resolved["shortcut_args"])

        cmd = [target] + effective_args
        raw_cwd = cwd or resolved.get("shortcut_cwd")
        clean_cwd = sanitize_launch_cwd(target, raw_cwd)

        popen_kwargs = {
            "cwd": clean_cwd,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "shell": False,
        }
        if platform.system() == "Windows":
            # Break away from Omega's Win32 Job Object so restored apps stay open if Omega exits
            popen_kwargs["creationflags"] = 0x00000200 | 0x01000000  # CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB

        try:
            process = subprocess.Popen(cmd, **popen_kwargs)
        except OSError:
            # Retry without CREATE_BREAKAWAY_FROM_JOB if restricted by parent sandbox/job
            popen_kwargs.pop("creationflags", None)
            if platform.system() == "Windows":
                popen_kwargs["creationflags"] = 0x00000200
            process = subprocess.Popen(cmd, **popen_kwargs)

        # Check immediate non-zero exit (ignore MagicMock in unit tests)
        rc = process.poll()
        if isinstance(rc, int) and rc != 0:
            err_msg = f"Process exited immediately with code {rc}"
            action_logger.error(f"Failed to open {app_name_or_path}: {err_msg}")
            return {
                "success": False,
                "action": "open_application",
                "app": app_name_or_path,
                "target": target,
                "error": err_msg,
            }

        action_logger.info(f"Opened application: {app_name_or_path} (PID: {process.pid}, args={effective_args})")
        return {
            "success": True,
            "action": "open_application",
            "app": app_name_or_path,
            "target": target,
            "pid": process.pid,
        }
    except Exception as e:
        # Fallback to os.startfile if subprocess fails (e.g. .lnk or elevation wrapper)
        if platform.system() == "Windows" and target and os.path.exists(target):
            try:
                os.startfile(target)
                action_logger.info(f"Opened application via startfile fallback: {target}")
                return {
                    "success": True,
                    "action": "open_application",
                    "app": app_name_or_path,
                    "target": target,
                    "method": "startfile",
                }
            except Exception as fallback_err:
                action_logger.error(f"Fallback os.startfile failed for {target}: {fallback_err}")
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
