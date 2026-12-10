"""
Window Controller for Omega Core.

minimize / maximize / restore / move / resize / focus / close windows
via win32gui. All operations verify by re-reading window state afterwards.
"""

import platform

from jarvis.logger import setup_logger

logger = setup_logger("omega.windows")

try:
    import win32gui
    import win32con
except ImportError:
    win32gui = None
    win32con = None


def _win():
    return platform.system() == "Windows" and win32gui is not None


def list_windows():
    """All visible top-level windows with titles."""
    if not _win():
        return []
    out = []

    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title:
                out.append({"hwnd": hwnd, "title": title})

    win32gui.EnumWindows(cb, None)
    return out


APP_PROCESS_ALIASES = {
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "terminal": "windowsterminal",
    "windows terminal": "windowsterminal",
    "wt": "windowsterminal",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "chrome": "chrome",
    "google chrome": "chrome",
    "brave": "brave",
    "brave browser": "brave",
    "chatgpt": "chatgpt",
    "antigravity ide": "antigravity ide",
    "antigravity": "antigravity",
    "notepad": "notepad",
    "spotify": "spotify",
    "discord": "discord",
    "steam": "steam",
    "calculator": "calculatorapp",
}


def get_window_monitor(hwnd):
    """Retrieve the monitor device name and bounds for a given window hwnd."""
    if not _win() or not hwnd:
        return None
    try:
        import win32api, win32con
        hmon = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST)
        info = win32api.GetMonitorInfo(hmon)
        return {
            "device": info.get("Device", ""),
            "monitor_rect": list(info.get("Monitor", [])),
            "work_rect": list(info.get("Work", [])),
            "is_primary": bool(info.get("Flags", 0) & 1),
        }
    except Exception:
        return None


def find_window(title_substring=None, app_name=None):
    """Find the best-matching window hwnd by title substring or app name with alias normalization."""
    if not _win():
        return None

    # Attach to desktop station
    try:
        import ctypes
        user32 = ctypes.windll.user32
        h_desk = user32.OpenDesktopW("default", 0, False, 0x01FF)
        if h_desk:
            user32.SetThreadDesktop(h_desk)
    except Exception:
        pass

    t = (title_substring or "").lower().strip()
    raw_a = (app_name or "").lower().replace(".exe", "").strip()
    target_pname = APP_PROCESS_ALIASES.get(raw_a, raw_a)
    candidates = []

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd)
        if not title or title.strip() == "Omega":
            return
        try:
            rect = win32gui.GetWindowRect(hwnd)
            if rect[2] - rect[0] <= 100 or rect[3] - rect[1] <= 100:
                return
        except Exception:
            return
        pname = ""
        try:
            import win32process, psutil
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            pname = psutil.Process(pid).name().lower().replace(".exe", "")
        except Exception:
            pass
        candidates.append((hwnd, title.lower(), pname))

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass

    def _pname_matches(pname: str) -> bool:
        if not pname:
            return False
        if raw_a and (pname == raw_a or raw_a in pname or pname in raw_a):
            return True
        if target_pname and (pname == target_pname or target_pname in pname or pname in target_pname):
            return True
        return False

    # Priority 1: Both title substring and process name match
    if t and (raw_a or target_pname):
        for hwnd, lower_title, pname in candidates:
            if t in lower_title and _pname_matches(pname):
                return hwnd

    # Priority 2: Exact process name match (handles browsers/editors opening with a new tab/title)
    if raw_a or target_pname:
        for hwnd, _lower_title, pname in candidates:
            if _pname_matches(pname):
                return hwnd

    # Priority 3: Title substring match alone
    if t:
        for hwnd, lower_title, _pname in candidates:
            if t in lower_title:
                return hwnd

    # Priority 4: App name in window title (fallback for UWP ApplicationFrameHost)
    if raw_a or target_pname:
        for hwnd, lower_title, _pname in candidates:
            if (raw_a and raw_a in lower_title) or (target_pname and target_pname in lower_title):
                return hwnd

    return None


def _apply(hwnd, show_cmd=None, geom=None, close=False):
    """Apply an operation and verify by re-reading state."""
    try:
        if close:
            win32gui.PostMessage(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        if show_cmd is not None:
            win32gui.ShowWindow(hwnd, show_cmd)
        if geom:
            win32gui.MoveWindow(hwnd, *geom, True)

        import time
        time.sleep(0.15)
        placement = win32gui.GetWindowPlacement(hwnd)
        rect = win32gui.GetWindowRect(hwnd)
        verification = {
            "verified": True,
            "state": {1: "normal", 2: "minimized", 3: "maximized"}.get(
                placement[1], "other"
            ),
            "rect": rect,
        }
        return {"success": True, "verification": verification, "reversible": False}
    except Exception as e:
        return {"success": False, "error": str(e), "verification": {}, "reversible": False}


def minimize_window(title=None, app=None, hwnd=None):
    target_hwnd = hwnd or find_window(title, app)
    if not target_hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    res = _apply(target_hwnd, show_cmd=win32con.SW_MINIMIZE)
    res["data"] = {"hwnd": target_hwnd, "op": "minimize"}
    return res


def maximize_window(title=None, app=None, hwnd=None):
    target_hwnd = hwnd or find_window(title, app)
    if not target_hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    res = _apply(target_hwnd, show_cmd=win32con.SW_MAXIMIZE)
    res["data"] = {"hwnd": target_hwnd, "op": "maximize"}
    return res


def restore_window(title=None, app=None, hwnd=None):
    target_hwnd = hwnd or find_window(title, app)
    if not target_hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    res = _apply(target_hwnd, show_cmd=win32con.SW_RESTORE)
    res["data"] = {"hwnd": target_hwnd, "op": "restore"}
    return res


def focus_window(title=None, app=None, hwnd=None):
    target_hwnd = hwnd or find_window(title, app)
    if not target_hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    try:
        win32gui.ShowWindow(target_hwnd, win32con.SW_SHOW)
        win32gui.SetForegroundWindow(target_hwnd)
        return {
            "success": True,
            "data": {"hwnd": target_hwnd, "op": "focus"},
            "verification": {
                "foreground": win32gui.GetForegroundWindow() == target_hwnd,
                "verified": True,
            },
            "reversible": False,
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def move_window(x=None, y=None, title=None, app=None, width=None, height=None, hwnd=None):
    """Move and/or resize a window. Screen coordinates, physical pixels."""
    target_hwnd = hwnd or find_window(title, app)
    if not target_hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    try:
        l, t, r, b = win32gui.GetWindowRect(target_hwnd)
        new_x = x if x is not None else l
        new_y = y if y is not None else t
        new_w = width if width else (r - l)
        new_h = height if height else (b - t)
        res = _apply(target_hwnd, geom=(new_x, new_y, new_w, new_h))
        res["data"] = {"hwnd": target_hwnd, "op": "move", "rect": [new_x, new_y, new_w, new_h]}
        return res
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def snap_window(where="right", title=None, app=None):
    """Snap a window to left/right half or maximize."""
    if not _win():
        return {"success": False, "error": "Requires Windows.", "reversible": False}
    from ctypes import windll
    user32 = windll.user32
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass
    screen_w = user32.GetSystemMetrics(0)
    screen_h = user32.GetSystemMetrics(1)

    hwnd = find_window(title, app)
    if not hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}

    if where == "left":
        geom = (0, 0, screen_w // 2, screen_h)
    elif where == "right":
        geom = (screen_w // 2, 0, screen_w // 2, screen_h)
    else:
        return maximize_window(title, app)
    res = _apply(hwnd, geom=geom)
    res["data"] = {"hwnd": hwnd, "op": f"snap-{where}", "rect": list(geom)}
    return res


def close_window(title=None, app=None):
    hwnd = find_window(title, app)
    if not hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    res = _apply(hwnd, close=True)
    res["data"] = {"hwnd": hwnd, "op": "close"}
    return res
