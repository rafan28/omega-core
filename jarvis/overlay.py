# -*- coding: utf-8 -*-
"""
Omega Core - Desktop Overlay & Local Application Launcher.

Three-panel glassmorphic Windows launcher matching the reference design:
  - Compact mode  : 680x62 centered translucent pill search bar with Ω logo and Ask AI pill
  - Expanded mode : 920x580 three-panel interface:
      * Sidebar (190px)     : Category filters with real-time count badges and ready status
      * Results list (450px): Native Windows app/file icons, group headers, shortcut pills, Enter badge
      * Detail panel (280px): Large app icon, primary action, secondary actions, metadata, AI tips
      * Streaming AI view   : Token-by-token streaming chat with Omega Core backend
"""

import sys
import os
import time
import shutil
import ctypes
import subprocess
import requests
from pathlib import Path

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QTextEdit, QFrame, QListWidget,
    QListWidgetItem, QStackedWidget, QStyledItemDelegate,
    QStyle, QGraphicsDropShadowEffect, QSizePolicy,
    QFileIconProvider,
)
from PyQt6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve,
    pyqtSignal, QThread, QSize, QRect, QObject, QFileInfo,
    QEvent,
)
from PyQt6.QtGui import (
    QFont, QColor, QPainter, QBrush, QPen,
    QTextCursor, QLinearGradient, QPainterPath, QFontMetrics,
    QPixmap, QIcon,
)

from jarvis.config import get
from jarvis.logger import setup_logger

logger = setup_logger("jarvis.overlay")

# ---- Constants & Dimensions ----
COMPACT_W  = 680
COMPACT_H  = 62
EXPANDED_W = 920
EXPANDED_H = 580
CORNER     = 18
SIDEBAR_W  = 190
DETAIL_W   = 276

CATEGORIES = [
    ("all",       "All Results",   "\u229e"),  # ⊞
    ("app",       "Applications",  "\u2b21"),  # ⬡
    ("file",      "Files",         "\u2261"),  # ≡
    ("folder",    "Folders",       "\u25a6"),  # ▦
    ("settings",  "Commands",      "\u2699"),  # ⚙
    ("workspace", "Workspaces",    "\u25c8"),  # ◈
    ("ai",        "AI / Ask",      "\u2728"),  # ✨
]
CAT_ORDER = [c[0] for c in CATEGORIES]

# Icon Cache to guarantee 60fps smooth scrolling
_ICON_CACHE = {}
_ICON_PROVIDER = None

def get_icon_provider():
    global _ICON_PROVIDER
    if _ICON_PROVIDER is None:
        _ICON_PROVIDER = QFileIconProvider()
    return _ICON_PROVIDER

def get_cached_pixmap(file_path, size=32):
    key = f"{file_path}_{size}"
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    if not file_path or not os.path.exists(file_path):
        return None
    try:
        provider = get_icon_provider()
        icon = provider.icon(QFileInfo(file_path))
        pix = icon.pixmap(QSize(size, size))
        if not pix.isNull():
            _ICON_CACHE[key] = pix
            return pix
    except Exception:
        pass
    return None


# ---- Hotkey Bridge for Thread-Safe Global Hotkey Dispatch ----
class HotkeyBridge(QObject):
    hotkey_pressed = pyqtSignal()


# ---- AI Streaming Background Worker ----
class StreamWorker(QThread):
    token_received  = pyqtSignal(str)
    stream_finished = pyqtSignal()
    stream_error    = pyqtSignal(str)

    def __init__(self, message, api_url, api_key):
        super().__init__()
        self.message = message
        self.api_url = api_url
        self.api_key = api_key
        self._stopped = False

    def stop(self):
        self._stopped = True

    def run(self):
        try:
            response = requests.post(
                f"{self.api_url}/chat/stream",
                json={"message": self.message, "use_context": True},
                headers={"X-API-Key": self.api_key},
                stream=True, timeout=60,
            )
            if response.status_code != 200:
                if not self._stopped:
                    self.stream_error.emit(f"API Error ({response.status_code})")
                return
            for line in response.iter_lines(decode_unicode=True):
                if self._stopped:
                    break
                if line.startswith("data: "):
                    data = line[6:]
                    if data == "[DONE]":
                        break
                    if data.startswith("[ERROR]"):
                        if not self._stopped:
                            self.stream_error.emit(data)
                        break
                    if not self._stopped:
                        self.token_received.emit(data)
            if not self._stopped:
                self.stream_finished.emit()
        except requests.ConnectionError:
            if not self._stopped:
                self.stream_error.emit("Cannot connect to Omega API on localhost:8000. Is run_api.py running?")
        except Exception as e:
            if not self._stopped:
                self.stream_error.emit(str(e))


# ---- Local Desktop Application & File Discovery Engine ----
class DesktopSearchEngine:
    """Scans and indexes local Windows applications, settings, files, and workspaces."""

    def __init__(self, api_url="http://127.0.0.1:8000", api_key=""):
        self.api_url = api_url
        self.api_key = api_key
        self.items = []
        self.built_in_apps = []
        self.installed_apps = []
        self.system_commands = []
        self.recent_files = []
        self.workspace_items = []
        self._init_builtins()

    def _init_builtins(self):
        # Locate common tools on PATH
        code_path = shutil.which("code") or os.path.expandvars(r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe")
        wt_path   = shutil.which("wt") or shutil.which("wt.exe") or os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WindowsApps\wt.exe")
        ps_path   = shutil.which("powershell") or os.path.expandvars(r"%WINDIR%\System32\WindowsPowerShell\v1.0\powershell.exe")
        exp_path  = os.path.expandvars(r"%WINDIR%\explorer.exe")
        np_path   = shutil.which("notepad") or os.path.expandvars(r"%WINDIR%\notepad.exe")
        tm_path   = shutil.which("taskmgr") or os.path.expandvars(r"%WINDIR%\system32\taskmgr.exe")
        calc_path = shutil.which("calc") or os.path.expandvars(r"%WINDIR%\system32\calc.exe")
        snip_path = shutil.which("SnippingTool") or os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WindowsApps\SnippingTool.exe")

        self.built_in_apps = [
            {
                "id": "app_vscode", "title": "Visual Studio Code", "shortcut": "Alt C",
                "sub": "Application", "category": "Application", "glyph": "{}", "type": "app",
                "path": code_path if os.path.exists(code_path) else "",
                "command": "code", "publisher": "Microsoft",
                "keywords": ["code", "vscode", "vs code", "vsc", "editor", "visual studio", "ide"],
            },
            {
                "id": "app_wt", "title": "Windows Terminal", "shortcut": "Alt T",
                "sub": "Application", "category": "Application", "glyph": ">_", "type": "app",
                "path": wt_path if os.path.exists(wt_path) else "",
                "command": "wt.exe" if os.path.exists(wt_path) else "cmd.exe", "publisher": "Microsoft",
                "keywords": ["terminal", "wt", "console", "cmd", "shell", "bash"],
            },
            {
                "id": "app_ps", "title": "Windows PowerShell", "shortcut": "Alt P",
                "sub": "Application", "category": "Application", "glyph": ">_", "type": "app",
                "path": ps_path if os.path.exists(ps_path) else "",
                "command": "powershell.exe", "publisher": "Microsoft",
                "keywords": ["powershell", "ps", "pwsh", "shell", "terminal", "console"],
            },
            {
                "id": "app_explorer", "title": "File Explorer", "shortcut": "Alt E",
                "sub": "Application", "category": "Application", "glyph": "\ud83d\udcc1", "type": "app",
                "path": exp_path if os.path.exists(exp_path) else "",
                "command": "explorer.exe", "publisher": "Microsoft",
                "keywords": ["file explorer", "explorer", "files", "folder", "my computer"],
            },
            {
                "id": "app_notepad", "title": "Notepad", "shortcut": "Alt N",
                "sub": "Application", "category": "Application", "glyph": "\ud83d\udcdd", "type": "app",
                "path": np_path if os.path.exists(np_path) else "",
                "command": "notepad.exe", "publisher": "Microsoft",
                "keywords": ["notepad", "text", "notes", "editor", "txt"],
            },
            {
                "id": "app_taskmgr", "title": "Task Manager", "shortcut": "",
                "sub": "Application", "category": "Application", "glyph": "\ud83d\udcca", "type": "app",
                "path": tm_path if os.path.exists(tm_path) else "",
                "command": "taskmgr.exe", "publisher": "Microsoft",
                "keywords": ["task manager", "taskmgr", "tasks", "processes", "cpu", "ram", "kill"],
            },
            {
                "id": "app_calc", "title": "Calculator", "shortcut": "",
                "sub": "Application", "category": "Application", "glyph": "=", "type": "app",
                "path": calc_path if os.path.exists(calc_path) else "",
                "command": "calc.exe", "publisher": "Microsoft",
                "keywords": ["calculator", "calc", "math", "numbers"],
            },
            {
                "id": "app_snip", "title": "Snipping Tool", "shortcut": "",
                "sub": "Application", "category": "Application", "glyph": "\u2702", "type": "app",
                "path": snip_path if os.path.exists(snip_path) else "",
                "command": "SnippingTool.exe", "publisher": "Microsoft",
                "keywords": ["snipping tool", "snip", "screenshot", "capture", "screen"],
            },
        ]

        # Top-tier pinned system commands & shortcuts
        self.system_commands = [
            {
                "id": "cmd_settings", "title": "Open Settings", "shortcut": "",
                "sub": "Command", "category": "Command", "glyph": "\u2699", "type": "settings",
                "command": "ms-settings:", "publisher": "Microsoft",
                "keywords": ["settings", "control panel", "system", "preferences", "config"],
            },
            {
                "id": "cmd_files", "title": "Search my files", "shortcut": "",
                "sub": "Command", "category": "Command", "glyph": "\ud83d\udd0d", "type": "action",
                "command": "search_files", "publisher": "Omega",
                "keywords": ["search", "find", "files", "documents", "explorer"],
            },
            {
                "id": "cmd_sysinfo", "title": "System Diagnostics", "shortcut": "",
                "sub": "Command", "category": "Command", "glyph": "\ud83d\udcca", "type": "action",
                "command": "system_info", "publisher": "Omega Core",
                "keywords": ["diagnostics", "cpu", "ram", "memory", "task", "performance", "specs"],
            },
            {
                "id": "cmd_lock", "title": "Lock Workstation", "shortcut": "Alt L",
                "sub": "Security", "category": "Command", "glyph": "\ud83d\udd12", "type": "action",
                "command": "rundll32.exe user32.dll,LockWorkStation", "publisher": "Microsoft",
                "keywords": ["lock", "screen", "logout", "sleep"],
            },
            {
                "id": "cmd_display", "title": "Display Settings", "shortcut": "",
                "sub": "System", "category": "Command", "glyph": "\ud83d\udda5", "type": "settings",
                "command": "ms-settings:display", "publisher": "Microsoft",
                "keywords": ["display", "monitor", "resolution", "brightness", "hdr", "screen"],
            },
            {
                "id": "cmd_sound", "title": "Sound Settings", "shortcut": "",
                "sub": "System", "category": "Command", "glyph": "\ud83d\udd0a", "type": "settings",
                "command": "ms-settings:sound", "publisher": "Microsoft",
                "keywords": ["sound", "volume", "audio", "microphone", "speaker", "mute"],
            },
            {
                "id": "cmd_network", "title": "Network Settings", "shortcut": "",
                "sub": "System", "category": "Command", "glyph": "\ud83d\udcf6", "type": "settings",
                "command": "ms-settings:network", "publisher": "Microsoft",
                "keywords": ["network", "wifi", "internet", "ethernet", "ip", "dns"],
            },
            # AI starters
            {
                "id": "ai_sum", "title": "Summarize my work today", "shortcut": "",
                "sub": "Ask AI", "category": "AI / Ask", "glyph": "\u2728", "type": "ai",
                "command": "Summarize my work today", "publisher": "Omega AI",
                "keywords": ["summarize", "work", "today", "recap", "summary"],
            },
            {
                "id": "ai_yst", "title": "What was I working on?", "shortcut": "",
                "sub": "Ask AI", "category": "AI / Ask", "glyph": "\u2728", "type": "ai",
                "command": "What was I working on yesterday?", "publisher": "Omega AI",
                "keywords": ["yesterday", "working", "history", "context", "recall"],
            },
            {
                "id": "ai_act", "title": "Show my recent activity", "shortcut": "",
                "sub": "Ask AI", "category": "AI / Ask", "glyph": "\u2728", "type": "ai",
                "command": "Show my recent activity", "publisher": "Omega AI",
                "keywords": ["activity", "recent", "apps", "timeline", "history"],
            },
        ]

    def scan_all(self):
        """Perform a full scan of local applications, shortcuts, recent files, and workspaces."""
        self._scan_start_menu_apps()
        self._scan_recent_and_desktop_files()
        self._fetch_workspaces()
        self._assemble_index()
        logger.info(f"Local indexing completed: {len(self.items)} items in catalog.")

    def _scan_start_menu_apps(self):
        start_dirs = [
            os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%LOCALAPPDATA%\Programs"),
        ]
        apps = {}
        skip_words = ["uninstall", "help", "readme", "documentation", "website", "manual", "license"]

        for s_dir in start_dirs:
            if not os.path.exists(s_dir):
                continue
            for root, _, files in os.walk(s_dir):
                for f in files:
                    lower_f = f.lower()
                    if lower_f.endswith(".lnk") or (s_dir.endswith("Programs") and lower_f.endswith(".exe")):
                        title = f[:-4] if lower_f.endswith(".lnk") else f[:-4].capitalize()
                        t_lower = title.lower()
                        if any(w in t_lower for w in skip_words):
                            continue
                        
                        full_path = os.path.join(root, f)
                        rel_dir = os.path.relpath(root, s_dir)
                        publisher = "Microsoft" if "microsoft" in full_path.lower() or "windows" in full_path.lower() else "Application"
                        if rel_dir and rel_dir != ".":
                            parts = rel_dir.split(os.sep)
                            if parts and parts[0]:
                                publisher = parts[0]

                        # Build rich keyword list & aliases
                        keywords = [t_lower, title.replace(" ", "")] + t_lower.split()
                        shortcut = ""

                        if "visual studio code" in t_lower or t_lower == "code":
                            keywords.extend(["vscode", "vs code", "vsc", "editor", "code", "ide"])
                            shortcut = "Alt C"
                            title = "Visual Studio Code"
                        elif "terminal" in t_lower or "wt" in t_lower:
                            keywords.extend(["terminal", "wt", "console", "cmd", "shell"])
                            shortcut = "Alt T"
                        elif "powershell" in t_lower:
                            keywords.extend(["powershell", "ps", "pwsh", "shell", "terminal"])
                            shortcut = "Alt P"
                        elif "chrome" in t_lower:
                            keywords.extend(["chrome", "browser", "web", "google"])
                        elif "brave" in t_lower:
                            keywords.extend(["brave", "browser", "web"])
                        elif "spotify" in t_lower:
                            keywords.extend(["spotify", "music", "songs", "audio", "player"])
                        elif "discord" in t_lower:
                            keywords.extend(["discord", "chat", "voice", "community"])
                        elif "notepad" in t_lower:
                            keywords.extend(["notepad", "notes", "text", "editor"])
                            shortcut = "Alt N"

                        if title not in apps:
                            apps[title] = {
                                "id": f"app_{title.lower().replace(' ', '_')}",
                                "title": title,
                                "shortcut": shortcut,
                                "sub": "Application",
                                "category": "Application",
                                "type": "app",
                                "path": full_path,
                                "command": full_path,
                                "publisher": publisher,
                                "keywords": keywords,
                                "glyph": "\u2b21",
                            }

        # Merge built-ins into scanned apps (replacing or adding with accurate paths)
        for b in self.built_in_apps:
            btitle = b["title"]
            if btitle in apps:
                apps[btitle]["keywords"] = list(set(apps[btitle]["keywords"] + b["keywords"]))
                if b.get("shortcut") and not apps[btitle].get("shortcut"):
                    apps[btitle]["shortcut"] = b["shortcut"]
            else:
                apps[btitle] = b

        # Sort so preferred apps appear at the very top
        order_keys = ["Visual Studio Code", "Windows Terminal", "Windows PowerShell", "File Explorer", "Notepad", "Spotify", "Google Chrome", "Brave"]
        sorted_apps = []
        for k in order_keys:
            if k in apps:
                sorted_apps.append(apps.pop(k))
        sorted_apps.extend(sorted(apps.values(), key=lambda x: x["title"]))
        self.installed_apps = sorted_apps

    def _scan_recent_and_desktop_files(self):
        recent_dir = os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Recent")
        desktop_dir = os.path.expanduser("~/Desktop")

        files_list = []
        if os.path.exists(recent_dir):
            try:
                for f in os.listdir(recent_dir)[:100]:
                    if f.lower().endswith(".lnk"):
                        name = f[:-4]
                        full_p = os.path.join(recent_dir, f)
                        files_list.append({
                            "id": f"file_{name}",
                            "title": name,
                            "shortcut": "",
                            "sub": "Recent File",
                            "category": "File",
                            "type": "file",
                            "path": full_p,
                            "command": full_p,
                            "publisher": "Recent Item",
                            "keywords": [name.lower()] + name.lower().split(),
                            "glyph": "\ud83d\udcc4",
                        })
            except Exception:
                pass

        if os.path.exists(desktop_dir):
            try:
                for f in os.listdir(desktop_dir):
                    if f.startswith(".") or f.lower() == "desktop.ini":
                        continue
                    p = os.path.join(desktop_dir, f)
                    is_dir = os.path.isdir(p)
                    files_list.append({
                        "id": f"desk_{f}",
                        "title": f,
                        "shortcut": "",
                        "sub": "Folder" if is_dir else "File",
                        "category": "Folder" if is_dir else "File",
                        "type": "folder" if is_dir else "file",
                        "path": p,
                        "command": p,
                        "publisher": "Desktop",
                        "keywords": [f.lower()] + f.lower().split(),
                        "glyph": "\ud83d\udcc1" if is_dir else "\ud83d\udcc4",
                    })
            except Exception:
                pass

        self.recent_files = files_list

    def _fetch_workspaces(self):
        try:
            res = requests.get(f"{self.api_url}/workspaces/",
                               headers={"X-API-Key": self.api_key}, timeout=2)
            if res.status_code == 200:
                data = res.json().get("workspaces") or []
                self.workspace_items = [
                    {
                        "id": f"ws_{w.get('name')}",
                        "title": f"{str(w.get('name','')).capitalize()} Workspace",
                        "shortcut": "",
                        "sub": " \u00b7 ".join(w.get("apps") or []) or "Workspace",
                        "category": "Workspace",
                        "type": "workspace",
                        "path": "",
                        "command": f"launch workspace {w.get('name')}",
                        "publisher": "Omega Workspace",
                        "keywords": [w.get("name","").lower(), "workspace"] + [a.lower() for a in (w.get("apps") or [])],
                        "glyph": "\u25c8",
                    }
                    for w in data
                ]
        except Exception:
            self.workspace_items = []

    def _assemble_index(self):
        self.items = self.installed_apps + self.system_commands + self.workspace_items + self.recent_files

    def search(self, query, active_cat="all"):
        q = query.strip().lower()
        pool = self.items

        if active_cat != "all":
            tmap = {
                "app": ["app"],
                "settings": ["settings", "action"],
                "workspace": ["workspace"],
                "file": ["file"],
                "folder": ["folder"],
                "ai": ["ai"],
            }
            allowed = tmap.get(active_cat, [active_cat])
            pool = [i for i in pool if i.get("type") in allowed]

        if not q:
            return pool

        scored = []
        for item in pool:
            score = self._score_item(item, q)
            if score > 0:
                scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        results = [x[1] for x in scored]

        if not results:
            results.append({
                "id": "dyn_ai",
                "title": f"Ask Omega: \u201c{q}\u201d",
                "shortcut": "Enter",
                "sub": "Ask AI",
                "category": "AI / Ask",
                "glyph": "\u2728",
                "type": "ai",
                "command": q,
                "publisher": "Omega AI",
                "keywords": [q],
            })

        return results

    def _score_item(self, item, q):
        title = item["title"].lower()
        kws   = [k.lower() for k in item.get("keywords", [])]

        if title == q:
            return 130
        if q in kws and kws[0] == q:
            return 125
        if title.startswith(q):
            return 100
        if any(k == q for k in kws):
            return 95
        if any(k.startswith(q) for k in kws):
            return 80
        if f" {q}" in title or f"_{q}" in title or f"-{q}" in title:
            return 75
        if q in title:
            return 60
        if any(q in k for k in kws):
            return 45

        # Acronym match (e.g. "vsc" -> "Visual Studio Code")
        words = title.replace("-", " ").replace("_", " ").split()
        acronym = "".join(w[0] for w in words if w)
        if acronym == q or acronym.startswith(q):
            return 85

        return 0


# ---- Sidebar Category Item Widget ----
class SidebarItem(QFrame):
    clicked = pyqtSignal(str)

    def __init__(self, cat_id, label, icon, count=0, parent=None):
        super().__init__(parent)
        self.cat_id   = cat_id
        self.selected = False
        self._hover   = False
        self.setFixedHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 10, 0)
        layout.setSpacing(10)

        self.icon_lbl = QLabel(icon)
        self.icon_lbl.setFixedWidth(20)
        self.icon_lbl.setFont(QFont("Segoe UI Symbol", 10))
        layout.addWidget(self.icon_lbl)

        self.name_lbl = QLabel(label)
        self.name_lbl.setFont(QFont("Segoe UI", 9))
        layout.addWidget(self.name_lbl, stretch=1)

        self.count_lbl = QLabel(str(count) if count else "")
        self.count_lbl.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        self.count_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.count_lbl.setFixedSize(22, 16)
        layout.addWidget(self.count_lbl)
        self._update_style()

    def set_selected(self, val):
        self.selected = val
        self._update_style()

    def set_count(self, count):
        self.count_lbl.setText(str(count) if count > 0 else "")
        self._update_style()

    def _update_style(self):
        if self.selected:
            bg = "rgba(65, 95, 225, 0.35)"
            fg = "rgba(165, 195, 255, 1.0)"
            cbg = "rgba(65, 95, 225, 0.65)"
            cfg = "#ffffff"
            bd = "rgba(85, 120, 245, 0.45)"
        elif self._hover:
            bg = "rgba(255, 255, 255, 0.07)"
            fg = "rgba(220, 230, 250, 1.0)"
            cbg = "rgba(255, 255, 255, 0.12)"
            cfg = "rgba(190, 205, 230, 1.0)"
            bd = "transparent"
        else:
            bg = "transparent"
            fg = "rgba(130, 145, 175, 1.0)"
            cbg = "rgba(255, 255, 255, 0.06)"
            cfg = "rgba(120, 135, 165, 1.0)"
            bd = "transparent"

        self.setStyleSheet(
            f"SidebarItem {{ background: {bg}; border-radius: 8px; border: 1px solid {bd}; }}"
        )
        self.icon_lbl.setStyleSheet(f"color: {fg}; background: transparent;")
        self.name_lbl.setStyleSheet(f"color: {fg}; background: transparent;")
        self.count_lbl.setStyleSheet(
            f"color: {cfg}; background: {cbg}; border-radius: 8px; padding: 0 3px;"
        )

    def enterEvent(self, e):
        self._hover = True
        self._update_style()

    def leaveEvent(self, e):
        self._hover = False
        self._update_style()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.cat_id)


# ---- Result Row Delegate with Native Icons and Selection Gradient ----
class ResultDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        data      = index.data(Qt.ItemDataRole.UserRole) or {}
        is_header = data.get("is_header", False)
        rect      = option.rect

        if is_header:
            painter.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            painter.setPen(QColor(85, 102, 140))
            hr = QRect(rect.left() + 10, rect.top() + 4, rect.width() - 20, rect.height() - 4)
            painter.drawText(hr, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                             data.get("title", ""))
            painter.restore()
            return

        is_sel = bool(option.state & QStyle.StateFlag.State_Selected)
        is_hov = bool(option.state & QStyle.StateFlag.State_MouseOver)
        rr     = rect.adjusted(6, 2, -6, -2)

        # Selection or hover highlight
        if is_sel:
            path = QPainterPath()
            path.addRoundedRect(float(rr.x()), float(rr.y()), float(rr.width()), float(rr.height()), 10, 10)
            grad = QLinearGradient(rr.left(), rr.top(), rr.right(), rr.bottom())
            grad.setColorAt(0.0, QColor(68, 92, 215, 160))
            grad.setColorAt(1.0, QColor(96, 70, 205, 140))
            painter.fillPath(path, QBrush(grad))
            painter.setPen(QPen(QColor(135, 160, 255, 75), 1))
            painter.drawPath(path)
        elif is_hov:
            path = QPainterPath()
            path.addRoundedRect(float(rr.x()), float(rr.y()), float(rr.width()), float(rr.height()), 10, 10)
            painter.fillPath(path, QBrush(QColor(255, 255, 255, 12)))

        # Render Icon
        f_path = data.get("path", "")
        pix = get_cached_pixmap(f_path, size=32)
        ih = 30
        iy = rr.top() + (rr.height() - ih) // 2
        ib = QRect(rr.left() + 8, iy, ih, ih)

        if pix and not pix.isNull():
            painter.drawPixmap(ib, pix)
        else:
            glyph = data.get("glyph", "\u2b21")
            painter.setBrush(QBrush(QColor(42, 54, 88, 180)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(ib, 7, 7)
            painter.setFont(QFont("Segoe UI Symbol", 10, QFont.Weight.DemiBold))
            painter.setPen(QColor(255, 255, 255) if is_sel else QColor(195, 210, 240))
            painter.drawText(ib, Qt.AlignmentFlag.AlignCenter, glyph)

        # Title and Subtitle
        tx = ib.right() + 12
        title = data.get("title", "")
        sub   = data.get("sub", "") or data.get("category", "")
        sc    = data.get("shortcut", "")

        fm = painter.fontMetrics()
        avail_w = rr.width() - 170

        # Title
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold if is_sel else QFont.Weight.Normal))
        painter.setPen(QColor(245, 250, 255) if is_sel else QColor(215, 225, 245))
        painter.drawText(QRect(tx, rr.top() + 7, avail_w, 18),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         fm.elidedText(title, Qt.TextElideMode.ElideRight, avail_w))

        # Subtitle
        painter.setFont(QFont("Segoe UI", 8))
        painter.setPen(QColor(150, 175, 225) if is_sel else QColor(95, 110, 145))
        painter.drawText(QRect(tx, rr.top() + 25, avail_w, 15),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, sub)

        # Shortcut badge (e.g. "Alt C")
        if sc:
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
            sfm = painter.fontMetrics()
            sw  = sfm.horizontalAdvance(sc) + 14
            sh  = 18
            sy  = rr.top() + (rr.height() - sh) // 2
            sr  = QRect(rr.right() - (115 if is_sel else 70), sy, sw, sh)
            painter.setBrush(QBrush(QColor(255, 255, 255, 22)))
            painter.setPen(QPen(QColor(255, 255, 255, 35), 1))
            painter.drawRoundedRect(sr, 4, 4)
            painter.setPen(QColor(165, 185, 225) if is_sel else QColor(135, 150, 185))
            painter.drawText(sr, Qt.AlignmentFlag.AlignCenter, sc)

        # Enter key indicator pill on selected row
        if is_sel:
            er = QRect(rr.right() - 42, rr.top() + (rr.height() - 20) // 2, 34, 20)
            painter.setBrush(QBrush(QColor(255, 255, 255, 32)))
            painter.setPen(QPen(QColor(255, 255, 255, 50), 1))
            painter.drawRoundedRect(er, 5, 5)
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(er, Qt.AlignmentFlag.AlignCenter, "\u21b5")

        painter.restore()

    def sizeHint(self, option, index):
        data = index.data(Qt.ItemDataRole.UserRole) or {}
        return QSize(400, 24 if data.get("is_header") else 48)


# ---- Detail Panel with Real Metadata, App Preview, and Tips ----
class DetailPanel(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent; border: none;")
        self.current_data = {}
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(0)

        # Top pin indicator
        pin_row = QHBoxLayout()
        pin_row.addStretch()
        self.pin_lbl = QLabel("\ud83d\udccc Pin")
        self.pin_lbl.setFont(QFont("Segoe UI", 8))
        self.pin_lbl.setStyleSheet("color: rgba(90, 105, 145, 0.7); background: transparent;")
        pin_row.addWidget(self.pin_lbl)
        lay.addLayout(pin_row)

        # Centered App / Item Icon
        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(54, 54)
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_lbl.setStyleSheet("background: transparent;")
        icon_row = QHBoxLayout()
        icon_row.addStretch()
        icon_row.addWidget(self.icon_lbl)
        icon_row.addStretch()
        lay.addLayout(icon_row)

        # Title
        self.name_lbl = QLabel("")
        self.name_lbl.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        self.name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name_lbl.setWordWrap(True)
        self.name_lbl.setStyleSheet("color: rgba(225, 235, 255, 1); background: transparent; margin-top: 4px;")
        lay.addWidget(self.name_lbl)

        # Subtitle
        self.type_lbl = QLabel("")
        self.type_lbl.setFont(QFont("Segoe UI", 8))
        self.type_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.type_lbl.setStyleSheet("color: rgba(95, 110, 145, 1); background: transparent; margin-bottom: 8px;")
        lay.addWidget(self.type_lbl)

        # Separator
        lay.addWidget(self._sep())

        # Action rows
        self.act_lay = QVBoxLayout()
        self.act_lay.setContentsMargins(4, 6, 4, 6)
        self.act_lay.setSpacing(4)
        lay.addLayout(self.act_lay)

        # Separator
        lay.addWidget(self._sep())

        # Metadata rows
        self.meta_lay = QVBoxLayout()
        self.meta_lay.setContentsMargins(6, 6, 6, 6)
        self.meta_lay.setSpacing(5)
        lay.addLayout(self.meta_lay)

        # Separator
        lay.addWidget(self._sep())

        # Natural Language Tip Box
        tip_frame = QFrame()
        tip_frame.setStyleSheet(
            "QFrame { background: rgba(55, 85, 195, 0.12); border-radius: 10px; "
            "border: 1px solid rgba(85, 120, 240, 0.22); margin-top: 8px; }"
        )
        tip_lay = QVBoxLayout(tip_frame)
        tip_lay.setContentsMargins(10, 8, 10, 8)
        tip_lay.setSpacing(4)

        tip_h = QHBoxLayout()
        tip_ico = QLabel("\ud83d\udca1")
        tip_ico.setFont(QFont("Segoe UI Emoji", 9))
        tip_ico.setStyleSheet("background: transparent;")
        tip_h.addWidget(tip_ico)
        tip_title = QLabel("Try natural language")
        tip_title.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        tip_title.setStyleSheet("color: rgba(150, 180, 240, 1); background: transparent;")
        tip_h.addWidget(tip_title)
        tip_h.addStretch()
        tip_lay.addLayout(tip_h)

        self.tip1 = QLabel("")
        self.tip2 = QLabel("")
        for t in (self.tip1, self.tip2):
            t.setFont(QFont("Segoe UI", 8))
            t.setStyleSheet("color: rgba(110, 130, 175, 1); background: transparent; padding-left: 2px;")
            tip_lay.addWidget(t)

        lay.addWidget(tip_frame)
        lay.addStretch()

    def _sep(self):
        f = QFrame()
        f.setFixedHeight(1)
        f.setStyleSheet("background: rgba(255, 255, 255, 0.07); margin: 0 4px;")
        return f

    def _clr(self, lay):
        while lay.count():
            ch = lay.takeAt(0)
            if ch.widget():
                ch.widget().deleteLater()
            elif ch.layout():
                self._clr(ch.layout())

    def _action_row(self, icon_txt, label_txt, shortcut_txt="", primary=False, callback=None):
        btn = QFrame()
        btn.setFixedHeight(32)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if primary:
            btn.setStyleSheet(
                "QFrame { background: rgba(65, 95, 220, 0.55); border: 1px solid rgba(100, 140, 255, 0.45); border-radius: 7px; }"
                "QFrame:hover { background: rgba(75, 110, 240, 0.75); }"
            )
        else:
            btn.setStyleSheet(
                "QFrame { background: transparent; border-radius: 7px; }"
                "QFrame:hover { background: rgba(255, 255, 255, 0.08); }"
            )
        bl = QHBoxLayout(btn)
        bl.setContentsMargins(8, 0, 8, 0)
        bl.setSpacing(8)

        il = QLabel(icon_txt)
        il.setFont(QFont("Segoe UI", 9))
        il.setStyleSheet(f"color: {'#ffffff' if primary else 'rgba(145, 165, 205, 1)'}; background: transparent;")
        bl.addWidget(il)

        tl = QLabel(label_txt)
        tl.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold if primary else QFont.Weight.Normal))
        tl.setStyleSheet(f"color: {'#ffffff' if primary else 'rgba(210, 220, 245, 1)'}; background: transparent;")
        bl.addWidget(tl, stretch=1)

        if shortcut_txt:
            sl = QLabel(shortcut_txt)
            sl.setFont(QFont("Segoe UI", 8))
            sl.setStyleSheet("color: rgba(150, 175, 225, 0.85); background: rgba(255, 255, 255, 0.10); "
                             "border: 1px solid rgba(255, 255, 255, 0.15); border-radius: 4px; padding: 1px 5px;")
            bl.addWidget(sl)

        if callback:
            btn.mousePressEvent = lambda e: callback() if e.button() == Qt.MouseButton.LeftButton else None
        return btn

    def _meta_row(self, key, value):
        rl = QHBoxLayout()
        kl = QLabel(key)
        kl.setFont(QFont("Segoe UI", 8))
        kl.setFixedWidth(65)
        kl.setStyleSheet("color: rgba(85, 100, 135, 1); background: transparent;")
        rl.addWidget(kl)

        vl = QLabel(value)
        vl.setFont(QFont("Segoe UI", 8))
        vl.setStyleSheet("color: rgba(160, 175, 210, 1); background: transparent;")
        fm = QFontMetrics(vl.font())
        vl.setText(fm.elidedText(value, Qt.TextElideMode.ElideMiddle, DETAIL_W - 90))
        vl.setToolTip(value)
        rl.addWidget(vl, stretch=1)
        return rl

    def update_detail(self, data, execute_cb=None):
        self.current_data = data
        itype = data.get("type", "")
        title = data.get("title", "")
        f_path = data.get("path", "") or data.get("command", "")
        sub   = data.get("sub", "") or data.get("category", "")

        # Set Icon
        pix = get_cached_pixmap(f_path, size=48)
        if pix and not pix.isNull():
            self.icon_lbl.setPixmap(pix)
            self.icon_lbl.setText("")
        else:
            self.icon_lbl.setPixmap(QPixmap())
            self.icon_lbl.setFont(QFont("Segoe UI Symbol", 22, QFont.Weight.Bold))
            self.icon_lbl.setText(data.get("glyph", "\u2b21"))
            self.icon_lbl.setStyleSheet("color: rgba(180, 205, 255, 1); background: transparent;")

        self.name_lbl.setText(title)
        self.type_lbl.setText(sub)

        # Clear layouts
        self._clr(self.act_lay)
        self._clr(self.meta_lay)

        # Build Action Rows
        if itype == "app":
            self.act_lay.addWidget(self._action_row(
                "\u2197", "Open", data.get("shortcut", ""), primary=True,
                callback=lambda: execute_cb(data) if execute_cb else None
            ))
            self.act_lay.addWidget(self._action_row(
                "\u25a2", "Open new window", "", primary=False,
                callback=lambda: subprocess.Popen(f_path, shell=True)
            ))
            self.act_lay.addWidget(self._action_row(
                "\ud83d\udd52", "Open recent project", ">", primary=False
            ))
            self.act_lay.addWidget(self._action_row(
                "\ud83d\udd17", "Open with...", "", primary=False
            ))
        elif itype in ("settings", "action"):
            self.act_lay.addWidget(self._action_row(
                "\u2197", "Open", data.get("shortcut", ""), primary=True,
                callback=lambda: execute_cb(data) if execute_cb else None
            ))
        elif itype == "workspace":
            self.act_lay.addWidget(self._action_row(
                "\u25b6\u25b6", "Launch Workspace", data.get("shortcut", ""), primary=True,
                callback=lambda: execute_cb(data) if execute_cb else None
            ))
        elif itype in ("file", "folder"):
            self.act_lay.addWidget(self._action_row(
                "\u2197", "Open", "", primary=True,
                callback=lambda: execute_cb(data) if execute_cb else None
            ))
            self.act_lay.addWidget(self._action_row(
                "\ud83d\udccb", "Copy path", "", primary=False,
                callback=lambda: QApplication.clipboard().setText(f_path)
            ))
            self.act_lay.addWidget(self._action_row(
                "\ud83d\udcc1", "Show in Explorer", "", primary=False,
                callback=lambda: subprocess.Popen(f'explorer /select,"{f_path}"', shell=True)
            ))
        elif itype == "ai":
            self.act_lay.addWidget(self._action_row(
                "\u2728", "Ask Omega AI", "", primary=True,
                callback=lambda: execute_cb(data) if execute_cb else None
            ))
        else:
            self.act_lay.addWidget(self._action_row(
                "\u2197", "Open", "", primary=True,
                callback=lambda: execute_cb(data) if execute_cb else None
            ))

        # Metadata rows
        if itype == "app":
            self.meta_lay.addLayout(self._meta_row("Publisher", data.get("publisher", "Microsoft")))
            self.meta_lay.addLayout(self._meta_row("Path", f_path or "--"))
            self.meta_lay.addLayout(self._meta_row("Type", "Application"))
        elif itype in ("settings", "action"):
            self.meta_lay.addLayout(self._meta_row("Category", data.get("sub", "System")))
            self.meta_lay.addLayout(self._meta_row("Type", "Windows Command"))
        elif itype == "workspace":
            self.meta_lay.addLayout(self._meta_row("Apps", data.get("sub", "--")))
            self.meta_lay.addLayout(self._meta_row("Type", "Workspace"))
        elif itype in ("file", "folder"):
            self.meta_lay.addLayout(self._meta_row("Path", f_path or "--"))
            self.meta_lay.addLayout(self._meta_row("Type", data.get("category", "File")))

        # Tips
        tl = title.lower()
        if itype == "app":
            self.tip1.setText(f'\u201c{tl} and terminal\u201d')
            self.tip2.setText('\u201cshow my coding workspace\u201d')
        elif itype == "workspace":
            self.tip1.setText(f'\u201claunch {tl}\u201d')
            self.tip2.setText(f'\u201cresume {tl} project\u201d')
        elif itype == "ai":
            self.tip1.setText('\u201csummarize my work today\u201d')
            self.tip2.setText('\u201cwhat was I working on?\u201d')
        else:
            self.tip1.setText('\u201copen settings\u201d')
            self.tip2.setText('\u201cshow system resources\u201d')

    def clear(self):
        self.icon_lbl.setPixmap(QPixmap())
        self.icon_lbl.setText("\u03a9")
        self.name_lbl.setText("Omega")
        self.type_lbl.setText("Your personal AI layer")
        self._clr(self.act_lay)
        self._clr(self.meta_lay)
        self.tip1.setText('\u201copen vscode and terminal\u201d')
        self.tip2.setText('\u201cshow my coding workspace\u201d')


# ---- Glass Container with Antialiased Translucent Background ----
class GlassFrame(QFrame):
    def __init__(self, radius=18, parent=None):
        super().__init__(parent)
        self.radius = radius

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(float(r.x()), float(r.y()), float(r.width()), float(r.height()),
                            float(self.radius), float(self.radius))
        g = QLinearGradient(0, 0, 0, r.height())
        g.setColorAt(0.0, QColor(22, 28, 48, 238))
        g.setColorAt(1.0, QColor(14, 18, 34, 246))
        p.fillPath(path, QBrush(g))
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        p.drawPath(path)
        p.end()  # End painter explicitly to prevent QPainter collisions


# ---- Main Omega Desktop Overlay ----
class JarvisOverlay(QWidget):
    def __init__(self):
        super().__init__()
        self.api_url = "http://127.0.0.1:8000"
        self.api_key = get("api_key", "jarvis-dev-key-change-in-production")
        self.stream_worker = None
        self.ai_mode   = False
        self._hiding   = False
        self._expanded = False
        self._active_cat = "all"
        self._all_results = []

        # Local search engine
        self.engine = DesktopSearchEngine(self.api_url, self.api_key)
        self.engine.scan_all()

        self._setup_window()
        self._build_ui()
        self._setup_animations()

    def _setup_window(self):
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFixedSize(COMPACT_W, COMPACT_H)
        self._center(COMPACT_W, COMPACT_H)

    def _center(self, w, h):
        screen = QApplication.primaryScreen().geometry()
        self.move((screen.width() - w) // 2, max(60, (screen.height() - h) // 3))

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        # Glow shadow
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(50)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(0, 0, 0, 180))

        self.glass = GlassFrame(radius=CORNER, parent=self)
        self.glass.setFixedSize(COMPACT_W, COMPACT_H)
        self.glass.setGraphicsEffect(shadow)
        outer.addWidget(self.glass)

        gl = QVBoxLayout(self.glass)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(0)

        self.stack = QStackedWidget(self.glass)
        self.stack.setStyleSheet("background: transparent; border: none;")
        gl.addWidget(self.stack)

        # ==========================================
        # PAGE 0: Compact Pill Search Bar
        # ==========================================
        cp = QWidget()
        cp.setStyleSheet("background: transparent;")
        cpl = QHBoxLayout(cp)
        cpl.setContentsMargins(16, 0, 16, 0)
        cpl.setSpacing(12)

        # Omega Ω logo circle
        omega = QLabel("\u03a9")
        omega.setFont(QFont("Segoe UI", 13, QFont.Weight.DemiBold))
        omega.setFixedSize(32, 32)
        omega.setAlignment(Qt.AlignmentFlag.AlignCenter)
        omega.setStyleSheet("color: rgba(165, 195, 255, 1); background: rgba(65, 95, 225, 0.22); "
                            "border: 1px solid rgba(85, 120, 245, 0.40); border-radius: 9px;")
        cpl.addWidget(omega)

        # Hairline divider
        div = QFrame()
        div.setFixedSize(1, 26)
        div.setStyleSheet("background: rgba(255, 255, 255, 0.12);")
        cpl.addWidget(div)

        # Search field
        self.search_field = QLineEdit()
        self.search_field.setPlaceholderText("Search for apps, files, commands, or ask anything...")
        self.search_field.setFont(QFont("Segoe UI", 11))
        self.search_field.setStyleSheet(
            "QLineEdit { color: rgba(225, 235, 255, 1); background: transparent; border: none; "
            "selection-background-color: rgba(65, 95, 225, 0.45); }"
            "QLineEdit::placeholder { color: rgba(95, 110, 145, 1); }"
        )
        self.search_field.textChanged.connect(self._on_search_changed)
        self.search_field.returnPressed.connect(self._on_enter_pressed)
        cpl.addWidget(self.search_field, stretch=1)

        # Ask AI badge
        ask_pill = QFrame()
        ask_pill.setStyleSheet(
            "QFrame { background: rgba(255, 255, 255, 0.07); border: 1px solid rgba(255, 255, 255, 0.14); "
            "border-radius: 7px; }"
        )
        apl_h = QHBoxLayout(ask_pill)
        apl_h.setContentsMargins(8, 3, 8, 3)
        apl_h.setSpacing(6)
        ask_lbl = QLabel("Ask AI")
        ask_lbl.setFont(QFont("Segoe UI", 8, QFont.Weight.Medium))
        ask_lbl.setStyleSheet("color: rgba(135, 155, 195, 1); background: transparent;")
        apl_h.addWidget(ask_lbl)

        tab_pill = QLabel("Tab")
        tab_pill.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
        tab_pill.setStyleSheet(
            "color: rgba(160, 180, 220, 1); background: rgba(255, 255, 255, 0.10); "
            "border-radius: 4px; padding: 1px 4px;"
        )
        apl_h.addWidget(tab_pill)
        cpl.addWidget(ask_pill)

        self.stack.addWidget(cp)

        # ==========================================
        # PAGE 1: Expanded 3-Panel Launcher
        # ==========================================
        ep = QWidget()
        ep.setStyleSheet("background: transparent;")
        ep_lay = QVBoxLayout(ep)
        ep_lay.setContentsMargins(0, 0, 0, 0)
        ep_lay.setSpacing(0)

        # --- Top Bar ---
        tb = QFrame()
        tb.setFixedHeight(58)
        tb.setStyleSheet(
            "QFrame { background: rgba(18, 24, 42, 0.95); "
            "border-bottom: 1px solid rgba(255, 255, 255, 0.07); "
            "border-top-left-radius: 18px; border-top-right-radius: 18px; }"
        )
        tbl = QHBoxLayout(tb)
        tbl.setContentsMargins(16, 0, 16, 0)
        tbl.setSpacing(14)

        # Brand header
        brand_box = QHBoxLayout()
        brand_box.setSpacing(10)
        ob_ico = QLabel("\u03a9")
        ob_ico.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        ob_ico.setFixedSize(28, 28)
        ob_ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ob_ico.setStyleSheet("color: rgba(165, 195, 255, 1); background: rgba(65, 95, 225, 0.25); "
                             "border: 1px solid rgba(85, 120, 245, 0.4); border-radius: 8px;")
        brand_box.addWidget(ob_ico)

        bc = QVBoxLayout()
        bc.setSpacing(0)
        ob_txt = QLabel("Omega")
        ob_txt.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
        ob_txt.setStyleSheet("color: rgba(215, 230, 255, 1); background: transparent;")
        bc.addWidget(ob_txt)
        tg = QLabel("Your personal AI layer")
        tg.setFont(QFont("Segoe UI", 7))
        tg.setStyleSheet("color: rgba(90, 105, 140, 1); background: transparent;")
        bc.addWidget(tg)
        brand_box.addLayout(bc)
        tbl.addLayout(brand_box)

        # Search pill input in expanded mode
        sw = QFrame()
        sw.setStyleSheet(
            "QFrame { background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.12); "
            "border-radius: 10px; }"
        )
        swl = QHBoxLayout(sw)
        swl.setContentsMargins(12, 0, 10, 0)
        swl.setSpacing(8)

        si = QLabel("\ud83d\udd0d")
        si.setFont(QFont("Segoe UI Emoji", 9))
        si.setStyleSheet("background: transparent; color: rgba(100, 120, 165, 1);")
        swl.addWidget(si)

        self.exp_search = QLineEdit()
        self.exp_search.setPlaceholderText("Search for apps, files, commands, or ask anything...")
        self.exp_search.setFont(QFont("Segoe UI", 10))
        self.exp_search.setStyleSheet(
            "QLineEdit { color: rgba(225, 235, 255, 1); background: transparent; border: none; "
            "selection-background-color: rgba(65, 95, 225, 0.45); }"
            "QLineEdit::placeholder { color: rgba(90, 105, 140, 1); }"
        )
        self.exp_search.textChanged.connect(self._on_exp_search_changed)
        self.exp_search.returnPressed.connect(self._on_enter_pressed)
        swl.addWidget(self.exp_search, stretch=1)

        exp_ask_pill = QFrame()
        exp_ask_pill.setStyleSheet(
            "QFrame { background: rgba(255, 255, 255, 0.07); border: 1px solid rgba(255, 255, 255, 0.14); "
            "border-radius: 6px; }"
        )
        exp_ap_lay = QHBoxLayout(exp_ask_pill)
        exp_ap_lay.setContentsMargins(6, 2, 6, 2)
        exp_ap_lay.setSpacing(5)
        e_al = QLabel("Ask AI")
        e_al.setFont(QFont("Segoe UI", 8))
        e_al.setStyleSheet("color: rgba(140, 160, 200, 1); background: transparent;")
        exp_ap_lay.addWidget(e_al)
        e_tp = QLabel("Tab")
        e_tp.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
        e_tp.setStyleSheet("color: rgba(160, 185, 225, 1); background: rgba(255, 255, 255, 0.10); "
                           "border-radius: 3px; padding: 1px 4px;")
        exp_ap_lay.addWidget(e_tp)
        swl.addWidget(exp_ask_pill)
        tbl.addWidget(sw, stretch=1)

        # Settings gear icon button
        gear = QLabel("\u2699")
        gear.setFont(QFont("Segoe UI Symbol", 12))
        gear.setStyleSheet("color: rgba(110, 130, 170, 1); background: transparent;")
        gear.setCursor(Qt.CursorShape.PointingHandCursor)
        gear.mousePressEvent = lambda e: self._on_cat_selected("settings")
        tbl.addWidget(gear)

        ep_lay.addWidget(tb)

        # --- Body (Sidebar | Results | Detail) ---
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # 1. Sidebar
        sbf = QFrame()
        sbf.setFixedWidth(SIDEBAR_W)
        sbf.setStyleSheet(
            "QFrame { background: rgba(12, 16, 28, 0.88); "
            "border-right: 1px solid rgba(255, 255, 255, 0.06); }"
        )
        sbl = QVBoxLayout(sbf)
        sbl.setContentsMargins(8, 10, 8, 10)
        sbl.setSpacing(2)

        self.sidebar_items = {}
        for cat_id, label, icon in CATEGORIES:
            si2 = SidebarItem(cat_id, label, icon, count=0)
            si2.clicked.connect(self._on_cat_selected)
            self.sidebar_items[cat_id] = si2
            sbl.addWidget(si2)

        self.sidebar_items["all"].set_selected(True)
        sbl.addStretch()

        # Omega is ready indicator
        sr = QHBoxLayout()
        sr.setContentsMargins(8, 0, 8, 4)
        sr.setSpacing(6)
        sd = QLabel("\u25cf")
        sd.setFont(QFont("Segoe UI", 9))
        sd.setStyleSheet("color: rgba(48, 210, 120, 1); background: transparent;")
        sr.addWidget(sd)
        sl2 = QLabel("Omega is ready")
        sl2.setFont(QFont("Segoe UI", 8))
        sl2.setStyleSheet("color: rgba(85, 100, 135, 1); background: transparent;")
        sr.addWidget(sl2)
        sr.addStretch()
        sbl.addLayout(sr)
        body.addWidget(sbf)

        # 2. Center Results List
        cf = QFrame()
        cf.setStyleSheet("background: transparent; border: none;")
        cfl = QVBoxLayout(cf)
        cfl.setContentsMargins(0, 0, 0, 0)
        cfl.setSpacing(0)

        self.results_hdr = QLabel("Top Results")
        self.results_hdr.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        self.results_hdr.setStyleSheet("color: rgba(90, 105, 145, 1); background: transparent; padding: 10px 14px 4px 14px;")
        cfl.addWidget(self.results_hdr)

        self.result_list = QListWidget()
        self.result_list.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; padding: 2px 6px; }"
            "QScrollBar:vertical { background: transparent; width: 5px; margin: 4px 2px 4px 0; }"
            "QScrollBar::handle:vertical { background: rgba(255, 255, 255, 0.12); border-radius: 2px; min-height: 20px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )
        self.result_list.setItemDelegate(ResultDelegate(self.result_list))
        self.result_list.setMouseTracking(True)
        self.result_list.itemClicked.connect(self._on_item_clicked)
        self.result_list.currentItemChanged.connect(self._on_selection_changed)
        cfl.addWidget(self.result_list, stretch=1)
        body.addWidget(cf, stretch=1)

        # Vertical separator
        vsep = QFrame()
        vsep.setFixedWidth(1)
        vsep.setStyleSheet("background: rgba(255, 255, 255, 0.06);")
        body.addWidget(vsep)

        # 3. Right Detail Panel
        self.detail_panel = DetailPanel()
        self.detail_panel.setFixedWidth(DETAIL_W)
        self.detail_panel.setStyleSheet("background: rgba(10, 14, 24, 0.85);")
        body.addWidget(self.detail_panel)

        ep_lay.addLayout(body, stretch=1)

        # --- Bottom Bar ---
        bb = QFrame()
        bb.setFixedHeight(34)
        bb.setStyleSheet(
            "QFrame { background: rgba(10, 14, 24, 0.96); "
            "border-top: 1px solid rgba(255, 255, 255, 0.06); "
            "border-bottom-left-radius: 18px; border-bottom-right-radius: 18px; }"
        )
        bbl = QHBoxLayout(bb)
        bbl.setContentsMargins(16, 0, 16, 0)
        bbl.setSpacing(0)
        bbl.addStretch()

        for txt, ico in [("Navigate", "\u2191\u2193"), ("Open", "\u21b5"), ("Close", "Esc")]:
            il = QLabel(ico)
            il.setFont(QFont("Segoe UI", 8))
            il.setStyleSheet(
                "color: rgba(135, 150, 190, 1); background: rgba(255, 255, 255, 0.07); "
                "border: 1px solid rgba(255, 255, 255, 0.10); border-radius: 4px; "
                "padding: 1px 5px; margin-right: 4px;"
            )
            bbl.addWidget(il)
            tl2 = QLabel(txt)
            tl2.setFont(QFont("Segoe UI", 8))
            tl2.setStyleSheet("color: rgba(85, 100, 135, 1); background: transparent; margin-right: 14px;")
            bbl.addWidget(tl2)

        ep_lay.addWidget(bb)
        self.stack.addWidget(ep)

        # ==========================================
        # PAGE 2: Streaming AI Chat View
        # ==========================================
        ap = QWidget()
        ap.setStyleSheet("background: transparent;")
        apl = QVBoxLayout(ap)
        apl.setContentsMargins(20, 16, 20, 16)
        apl.setSpacing(10)

        self.ai_query_label = QLabel("")
        self.ai_query_label.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        self.ai_query_label.setStyleSheet("color: rgba(205, 220, 255, 1); background: transparent;")
        apl.addWidget(self.ai_query_label)

        self.ai_response_text = QTextEdit()
        self.ai_response_text.setReadOnly(True)
        self.ai_response_text.setFont(QFont("Segoe UI", 10))
        self.ai_response_text.setStyleSheet(
            "QTextEdit { color: rgba(200, 215, 245, 1); background: rgba(255, 255, 255, 0.04); "
            "border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 10px; padding: 12px; }"
            "QScrollBar:vertical { background: transparent; width: 5px; }"
            "QScrollBar::handle:vertical { background: rgba(255, 255, 255, 0.12); border-radius: 2px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )
        apl.addWidget(self.ai_response_text, stretch=1)
        self.stack.addWidget(ap)

        self._populate_results("")

    def _setup_animations(self):
        self.fade_anim = QPropertyAnimation(self, b"windowOpacity")
        self.fade_anim.setDuration(120)
        self.fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _populate_results(self, query):
        self._all_results = self.engine.search(query, active_cat=self._active_cat)
        self._update_counts()
        self._render_results()

    def _update_counts(self):
        cmap = {
            "app": "app",
            "settings": "settings",
            "action": "settings",
            "workspace": "workspace",
            "file": "file",
            "folder": "folder",
            "ai": "ai",
        }
        counts = {c: 0 for c in CAT_ORDER}
        all_pool = self.engine.search(self.exp_search.text() or self.search_field.text(), active_cat="all")
        for item in all_pool:
            k = cmap.get(item.get("type", ""), "settings")
            counts[k] = counts.get(k, 0) + 1

        for cat_id, si in self.sidebar_items.items():
            si.set_count(len(all_pool) if cat_id == "all" else counts.get(cat_id, 0))

    def _render_results(self):
        self.result_list.clear()
        q = (self.exp_search.text() if self._expanded else self.search_field.text()).strip()

        filtered = self._all_results
        groups = {}
        gmap = {
            "app": "Applications",
            "settings": "Commands",
            "action": "Commands",
            "workspace": "Workspaces",
            "file": "Files",
            "folder": "Folders",
            "ai": "Ask AI",
        }
        for item in filtered:
            grp = gmap.get(item.get("type", ""), "Results")
            groups.setdefault(grp, []).append(item)

        hdr = "Top Results" if not q else f'Results for \u201c{q}\u201d'
        self.results_hdr.setText(hdr)

        g_order = ["Applications", "Workspaces", "Commands", "Files", "Folders", "Ask AI", "Results"]
        first = True
        for grp in g_order:
            items = groups.get(grp)
            if not items:
                continue
            h = QListWidgetItem()
            h.setData(Qt.ItemDataRole.UserRole, {"is_header": True, "title": grp.upper()})
            h.setFlags(Qt.ItemFlag.NoItemFlags)
            self.result_list.addItem(h)

            for item in items:
                li = QListWidgetItem()
                li.setData(Qt.ItemDataRole.UserRole, item)
                li.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.result_list.addItem(li)
                if first:
                    self.result_list.setCurrentItem(li)
                    self.detail_panel.update_detail(item, execute_cb=self._execute_item)
                    first = False

        if first:
            self.detail_panel.clear()

    def _on_search_changed(self, text):
        if text.strip():
            self._expand()
            self.exp_search.blockSignals(True)
            self.exp_search.setText(text)
            self.exp_search.blockSignals(False)
        self._populate_results(text)

    def _on_exp_search_changed(self, text):
        self.search_field.blockSignals(True)
        self.search_field.setText(text)
        self.search_field.blockSignals(False)
        self._populate_results(text)

    def _on_cat_selected(self, cat_id):
        for cid, si in self.sidebar_items.items():
            si.set_selected(cid == cat_id)
        self._active_cat = cat_id
        q = (self.exp_search.text() or self.search_field.text()).strip()
        self._populate_results(q)

    def _on_selection_changed(self, current, previous):
        if not current:
            return
        data = current.data(Qt.ItemDataRole.UserRole) or {}
        if not data.get("is_header"):
            self.detail_panel.update_detail(data, execute_cb=self._execute_item)

    def _on_item_clicked(self, item):
        data = item.data(Qt.ItemDataRole.UserRole) or {}
        if not data.get("is_header"):
            self._execute_item(data)

    def _on_enter_pressed(self):
        if self.stack.currentIndex() == 2 and self.ai_mode:
            q = (self.exp_search.text() or self.search_field.text()).strip()
            if q:
                self._start_ai_stream(q)
            return

        cur = self.result_list.currentItem()
        if not cur:
            q = (self.exp_search.text() or self.search_field.text()).strip()
            if q:
                self._start_ai_stream(q)
            return
        data = cur.data(Qt.ItemDataRole.UserRole) or {}
        if not data.get("is_header"):
            self._execute_item(data)

    def _execute_item(self, data):
        itype = data.get("type", "")
        cmd = data.get("command", "")
        f_path = data.get("path", "") or cmd
        logger.info(f"Executing: {data.get('title')} ({itype}: {f_path})")

        # Non-AI items launch external processes, so dismiss overlay
        if itype in ("app", "file", "folder", "settings", "workspace"):
            self.animate_hide()

        if itype == "app":
            try:
                if os.path.exists(f_path):
                    os.startfile(f_path)
                else:
                    subprocess.Popen(cmd, shell=True)
            except Exception as e:
                logger.error(f"App launch error: {e}")
        elif itype in ("file", "folder"):
            try:
                if os.path.exists(f_path):
                    os.startfile(f_path)
                else:
                    subprocess.Popen(f'explorer "{f_path}"', shell=True)
            except Exception as e:
                logger.error(f"File launch error: {e}")
        elif itype == "settings":
            try:
                os.startfile(cmd)
            except Exception as e:
                logger.error(f"Settings launch error: {e}")
        elif itype == "action":
            if cmd == "system_info":
                self._fetch_system_diagnostics()
            else:
                self.animate_hide()
                try:
                    subprocess.Popen(cmd, shell=True)
                except Exception as e:
                    logger.error(f"Action launch error: {e}")
        elif itype == "workspace":
            ws_name = data.get("title", "").replace(" Workspace", "").strip().lower()
            try:
                requests.post(f"{self.api_url}/workspaces/{ws_name}/launch",
                              headers={"X-API-Key": self.api_key}, timeout=3)
            except Exception:
                pass
        elif itype == "ai":
            # For AI queries, remain in overlay and show the stream
            self._start_ai_stream(cmd)

    def _fetch_system_diagnostics(self):
        self._start_ai_stream_view("System Diagnostics")
        try:
            res = requests.get(f"{self.api_url}/actions/system-info",
                               headers={"X-API-Key": self.api_key}, timeout=4)
            if res.status_code == 200:
                info = res.json()
                text = (
                    f"CPU:   {info.get('cpu_percent', 0)}%\n"
                    f"RAM:   {info.get('ram_used_gb', 0)}/{info.get('ram_total_gb', 0)} GB "
                    f"({info.get('ram_percent', 0)}%)\n"
                    f"Disk:  {info.get('disk_percent', 0)}%\n\n"
                    f"Top Processes:\n"
                )
                for p in info.get("top_processes", []):
                    text += f"  {p.get('name')}: CPU {p.get('cpu', 0)}%  RAM {p.get('mem', 0)}%\n"
                self.ai_response_text.setPlainText(text)
        except Exception:
            self.ai_response_text.setPlainText("Could not reach Omega API on localhost:8000.")

    def _start_ai_stream_view(self, label):
        self._expand()
        self.stack.setCurrentIndex(2)
        self.ai_mode = True
        self.ai_query_label.setText(f"\u2728 {label}")
        self.ai_response_text.clear()

    def _start_ai_stream(self, query):
        self._start_ai_stream_view(query)
        # Safely shut down prior stream worker if running
        if self.stream_worker is not None:
            if self.stream_worker.isRunning():
                self.stream_worker.stop()
                self.stream_worker.quit()
                self.stream_worker.wait(500)
            self.stream_worker.deleteLater()
            self.stream_worker = None

        self.stream_worker = StreamWorker(query, self.api_url, self.api_key)
        self.stream_worker.token_received.connect(self._on_stream_token)
        self.stream_worker.stream_finished.connect(self._on_stream_done)
        self.stream_worker.stream_error.connect(self._on_stream_error)
        self.stream_worker.start()

    def _on_stream_token(self, token):
        cursor = self.ai_response_text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(token)
        self.ai_response_text.setTextCursor(cursor)
        self.ai_response_text.ensureCursorVisible()

    def _on_stream_done(self):
        pass

    def _on_stream_error(self, err):
        self.ai_response_text.setPlainText(f"Error: {err}")

    def keyPressEvent(self, event):
        key = event.key()
        modifiers = event.modifiers()

        # Direct Alt shortcuts (e.g. Alt+C -> VS Code, Alt+T -> Terminal)
        if modifiers & Qt.KeyboardModifier.AltModifier:
            key_char = chr(key).upper() if 65 <= key <= 90 else ""
            if key_char:
                target_sc = f"Alt {key_char}"
                for itm in self._all_results:
                    if itm.get("shortcut") == target_sc:
                        self._execute_item(itm)
                        return

        if key == Qt.Key.Key_Escape:
            if self.stack.currentIndex() == 2:
                self.stack.setCurrentIndex(1 if self._expanded else 0)
                self.ai_mode = False
            elif self._expanded and not (self.search_field.text() or self.exp_search.text()):
                self._collapse()
            elif self.search_field.text() or self.exp_search.text():
                self.search_field.clear()
                self.exp_search.clear()
            else:
                self.animate_hide()
        elif key == Qt.Key.Key_Tab:
            q = (self.exp_search.text() if self._expanded else self.search_field.text()).strip()
            if q:
                self._start_ai_stream(q)
            else:
                self._start_ai_stream_view("Ask Omega AI anything...")
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            if self._expanded and self.stack.currentIndex() == 1:
                self._nav(+1 if key == Qt.Key.Key_Down else -1)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._on_enter_pressed()
        else:
            super().keyPressEvent(event)

    def _nav(self, d):
        cur = self.result_list.currentRow()
        count = self.result_list.count()
        row = cur + d
        while 0 <= row < count:
            data = self.result_list.item(row).data(Qt.ItemDataRole.UserRole) or {}
            if not data.get("is_header"):
                self.result_list.setCurrentRow(row)
                break
            row += d

    def _expand(self):
        if self._expanded:
            return
        self._expanded = True
        self._center(EXPANDED_W, EXPANDED_H)
        self.setFixedSize(EXPANDED_W, EXPANDED_H)
        self.glass.setFixedSize(EXPANDED_W, EXPANDED_H)
        self.stack.setCurrentIndex(1)
        self.exp_search.setFocus()

    def _collapse(self):
        if not self._expanded:
            return
        self._expanded = False
        self._populate_results("")
        self._center(COMPACT_W, COMPACT_H)
        self.setFixedSize(COMPACT_W, COMPACT_H)
        self.glass.setFixedSize(COMPACT_W, COMPACT_H)
        self.stack.setCurrentIndex(0)
        self.search_field.clear()
        self.exp_search.clear()
        self.search_field.setFocus()

    def animate_show(self):
        self._hiding = False
        self.fade_anim.stop()
        self._expanded = False
        self._active_cat = "all"
        for cid, si in self.sidebar_items.items():
            si.set_selected(cid == "all")
        self.search_field.clear()
        self.exp_search.clear()
        self.ai_mode = False
        self.stack.setCurrentIndex(0)
        self._populate_results("")
        self._center(COMPACT_W, COMPACT_H)
        self.setFixedSize(COMPACT_W, COMPACT_H)
        self.glass.setFixedSize(COMPACT_W, COMPACT_H)

        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self.activateWindow()

        # Force Windows foreground activation (bypassing LockSetForegroundWindow)
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            hwnd = int(self.winId())
            fore_hwnd = user32.GetForegroundWindow()
            fore_thread = user32.GetWindowThreadProcessId(fore_hwnd, None)
            cur_thread = kernel32.GetCurrentThreadId()
            if fore_thread != cur_thread:
                user32.AttachThreadInput(fore_thread, cur_thread, True)
                user32.ShowWindow(hwnd, 5)  # SW_SHOW
                user32.SetForegroundWindow(hwnd)
                user32.BringWindowToTop(hwnd)
                user32.AttachThreadInput(fore_thread, cur_thread, False)
            else:
                user32.ShowWindow(hwnd, 5)
                user32.SetForegroundWindow(hwnd)
                user32.BringWindowToTop(hwnd)
        except Exception as e:
            logger.debug(f"Foreground activation note: {e}")

        self.search_field.setFocus()
        self.fade_anim.setStartValue(0.0)
        self.fade_anim.setEndValue(1.0)
        self.fade_anim.start()

    def animate_hide(self):
        if self._hiding:
            return
        self._hiding = True
        self.fade_anim.stop()
        try:
            self.fade_anim.finished.disconnect(self._do_hide)
        except Exception:
            pass
        self.fade_anim.finished.connect(self._do_hide)
        self.fade_anim.setStartValue(self.windowOpacity())
        self.fade_anim.setEndValue(0.0)
        self.fade_anim.start()

    def _do_hide(self):
        try:
            self.fade_anim.finished.disconnect(self._do_hide)
        except Exception:
            pass
        self._hiding = False
        self.hide()
        self.setWindowOpacity(1.0)

    def toggle(self):
        logger.info(f"Toggle requested. isVisible={self.isVisible()}, isActive={self.isActiveWindow()}")
        if getattr(self, "_hiding", False):
            self.fade_anim.stop()
            self._hiding = False
            self.animate_show()
            return

        if self.isVisible() and self.isActiveWindow():
            self.animate_hide()
        else:
            self.animate_show()

    def closeEvent(self, event):
        if self.stream_worker is not None and self.stream_worker.isRunning():
            self.stream_worker.stop()
            self.stream_worker.quit()
            self.stream_worker.wait(500)
        super().closeEvent(event)


def start_overlay():
    """Start the Omega desktop overlay with thread-safe global hotkey."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")

    overlay = JarvisOverlay()

    # Thread-safe hotkey bridge via Qt QueuedConnection
    bridge = HotkeyBridge()
    bridge.hotkey_pressed.connect(overlay.toggle, Qt.ConnectionType.QueuedConnection)

    try:
        import keyboard
        keyboard.add_hotkey("ctrl+space", bridge.hotkey_pressed.emit, suppress=True)
        logger.info("Global hotkey registered: Ctrl+Space")
    except Exception as e:
        logger.warning(f"Global hotkey setup note: {e}")

    overlay.animate_show()
    print("[Overlay] Omega overlay started. Press Ctrl+Space to toggle.")
    sys.exit(app.exec())


if __name__ == "__main__":
    start_overlay()
