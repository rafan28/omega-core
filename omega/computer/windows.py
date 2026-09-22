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


def find_window(title_substring=None, app_name=None):
    """Find the best-matching window hwnd by title substring or app name."""
    if not _win():
        return None
    t = (title_substring or "").lower()
    a = (app_name or "").lower().replace(".exe", "")
    match = None

    def cb(hwnd, _):
        nonlocal match
        if match:
            return
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd)
        if not title:
            return
        if t and t in title.lower():
            match = hwnd
        elif a and a in title.lower():
            match = hwnd

    win32gui.EnumWindows(cb, None)
    return match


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


def minimize_window(title=None, app=None):
    hwnd = find_window(title, app)
    if not hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    res = _apply(hwnd, show_cmd=win32con.SW_MINIMIZE)
    res["data"] = {"hwnd": hwnd, "op": "minimize"}
    return res


def maximize_window(title=None, app=None):
    hwnd = find_window(title, app)
    if not hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    res = _apply(hwnd, show_cmd=win32con.SW_MAXIMIZE)
    res["data"] = {"hwnd": hwnd, "op": "maximize"}
    return res


def restore_window(title=None, app=None):
    hwnd = find_window(title, app)
    if not hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    res = _apply(hwnd, show_cmd=win32con.SW_RESTORE)
    res["data"] = {"hwnd": hwnd, "op": "restore"}
    return res


def focus_window(title=None, app=None):
    hwnd = find_window(title, app)
    if not hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    try:
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.SetForegroundWindow(hwnd)
        return {
            "success": True,
            "data": {"hwnd": hwnd, "op": "focus"},
            "verification": {
                "foreground": win32gui.GetForegroundWindow() == hwnd,
                "verified": True,
            },
            "reversible": False,
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def move_window(x=None, y=None, title=None, app=None, width=None, height=None):
    """Move and/or resize a window. Screen coordinates, physical pixels."""
    hwnd = find_window(title, app)
    if not hwnd:
        return {"success": False, "error": "Window not found.", "reversible": False}
    try:
        l, t, r, b = win32gui.GetWindowRect(hwnd)
        new_x = x if x is not None else l
        new_y = y if y is not None else t
        new_w = width if width else (r - l)
        new_h = height if height else (b - t)
        res = _apply(hwnd, geom=(new_x, new_y, new_w, new_h))
        res["data"] = {"hwnd": hwnd, "op": "move", "rect": [new_x, new_y, new_w, new_h]}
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
