"""
Omega Core — Raycast Desktop Overlay.

Pixel-perfect Windows command palette modeled directly after Raycast.
Features instant fuzzy search across applications, Windows settings,
workspaces, files, system commands, Tab to Ask AI mode, and inline streaming.
"""

import sys
import os
import subprocess
import requests
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QTextEdit, QFrame, QListWidget,
    QListWidgetItem, QStackedWidget, QStyledItemDelegate,
    QStyleOptionViewItem, QStyle, QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
)
from PyQt6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve,
    pyqtSignal, QThread, QSize, QRect,
)
from PyQt6.QtGui import (
    QFont, QColor, QPainter, QBrush, QPen,
    QCursor, QTextCursor,
)
from jarvis.config import get
from jarvis.logger import setup_logger

logger = setup_logger("jarvis.overlay")

# ─── Exact Raycast Palette Constants ───────────────────────────────

BG_WINDOW = "#1A1A1E"
BG_SEARCH = "#1A1A1E"
BG_ROW_HOVER = "#24252B"
BG_ROW_SELECTED = "#2F3038"
BG_ICON_TILE = "#272830"
BG_PILL = "#2C2D35"
BORDER_WINDOW = "#2C2D34"
BORDER_PILL = "#3C3D47"

TEXT_WHITE = "#FFFFFF"
TEXT_PRIMARY = "#EDEDF0"
TEXT_SECONDARY = "#93939E"
TEXT_MUTED = "#64646E"
TEXT_HEADER = "#72727D"

ACCENT_BLUE = "#3B82F6"
STATUS_GREEN = "#22C55E"
STATUS_AMBER = "#F59E0B"
STATUS_RED = "#EF4444"

OVERLAY_WIDTH = 750
OVERLAY_HEIGHT = 480
CORNER_RADIUS = 12


# ─── Streaming Background Thread ───────────────────────────────────

class StreamWorker(QThread):
    """Background worker that streams AI response tokens from FastAPI."""
    token_received = pyqtSignal(str)
    stream_finished = pyqtSignal()
    stream_error = pyqtSignal(str)

    def __init__(self, message, api_url, api_key):
        super().__init__()
        self.message = message
        self.api_url = api_url
        self.api_key = api_key

    def run(self):
        try:
            response = requests.post(
                f"{self.api_url}/chat/stream",
                json={"message": self.message, "use_context": True},
                headers={"X-API-Key": self.api_key},
                stream=True,
                timeout=60,
            )

            if response.status_code != 200:
                self.stream_error.emit(f"API Error ({response.status_code})")
                return

            for line in response.iter_lines(decode_unicode=True):
                if line.startswith("data: "):
                    data = line[6:]
                    if data == "[DONE]":
                        break
                    if data.startswith("[ERROR]"):
                        self.stream_error.emit(data)
                        break
                    self.token_received.emit(data)

            self.stream_finished.emit()

        except requests.ConnectionError:
            self.stream_error.emit("Cannot connect to Omega API on localhost:8000.")
        except Exception as e:
            self.stream_error.emit(str(e))


# ─── Custom Raycast Delegate for Headers & Items ──────────────────

class RaycastItemDelegate(QStyledItemDelegate):
    """
    Renders items exactly like Raycast:
    - Section headers ("Results", "Files", "Workspaces")
    - Clean 42px rows with icon tile, title, shortcut pills, subtitle, and category tag
    """

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        data = index.data(Qt.ItemDataRole.UserRole) or {}
        is_header = data.get("is_header", False)
        rect = option.rect

        # ── Section Header ──
        if is_header:
            header_text = data.get("title", "")
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
            painter.setPen(QColor(TEXT_HEADER))
            header_rect = QRect(rect.left() + 16, rect.top() + 4, rect.width() - 32, rect.height() - 4)
            painter.drawText(header_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, header_text)
            painter.restore()
            return

        # ── Normal Result Row ──
        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)
        row_rect = rect.adjusted(10, 2, -10, -2)

        # Background capsule
        if is_selected:
            painter.setBrush(QBrush(QColor(BG_ROW_SELECTED)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(row_rect, 7, 7)
        elif bool(option.state & QStyle.StateFlag.State_MouseOver):
            painter.setBrush(QBrush(QColor(BG_ROW_HOVER)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(row_rect, 7, 7)

        icon_text = data.get("icon", "●")
        title = data.get("title", "")
        shortcut = data.get("shortcut", "")
        sub = data.get("sub", "")
        category = data.get("category", "")

        # 1. Left Icon Container
        icon_box = QRect(row_rect.left() + 8, row_rect.top() + (row_rect.height() - 24) // 2, 24, 24)
        painter.setBrush(QBrush(QColor(BG_ICON_TILE)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(icon_box, 6, 6)

        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        painter.setPen(QColor(TEXT_WHITE if is_selected else TEXT_PRIMARY))
        painter.drawText(icon_box, Qt.AlignmentFlag.AlignCenter, icon_text)

        # 2. Item Title
        cur_x = icon_box.right() + 12
        title_font = QFont("Segoe UI", 10, QFont.Weight.Medium if is_selected else QFont.Weight.Normal)
        painter.setFont(title_font)
        painter.setPen(QColor(TEXT_WHITE if is_selected else TEXT_PRIMARY))

        # Measure title width
        fm = painter.fontMetrics()
        title_w = fm.horizontalAdvance(title)
        title_rect = QRect(cur_x, row_rect.top(), title_w + 4, row_rect.height())
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)
        cur_x += title_w + 8

        # 3. Inline Shortcut Pill (e.g. "Alt P")
        if shortcut:
            sc_font = QFont("Segoe UI", 8)
            painter.setFont(sc_font)
            sc_fm = painter.fontMetrics()
            sc_w = sc_fm.horizontalAdvance(shortcut) + 10
            sc_rect = QRect(cur_x, row_rect.top() + (row_rect.height() - 18) // 2, sc_w, 18)

            painter.setBrush(QBrush(QColor(BG_PILL)))
            painter.setPen(QPen(QColor(BORDER_PILL), 1))
            painter.drawRoundedRect(sc_rect, 4, 4)

            painter.setPen(QColor(TEXT_SECONDARY))
            painter.drawText(sc_rect, Qt.AlignmentFlag.AlignCenter, shortcut)
            cur_x += sc_w + 8

        # 4. Optional Subtitle (e.g. "System")
        if sub:
            sub_font = QFont("Segoe UI", 9)
            painter.setFont(sub_font)
            painter.setPen(QColor(TEXT_MUTED))
            sub_rect = QRect(cur_x, row_rect.top(), 200, row_rect.height())
            painter.drawText(sub_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, sub)

        # 5. Right Aligned Category Tag (e.g. "Application", "Windows Settings")
        if category:
            cat_font = QFont("Segoe UI", 9)
            painter.setFont(cat_font)
            painter.setPen(QColor(TEXT_SECONDARY))
            cat_rect = QRect(row_rect.right() - 170, row_rect.top(), 160, row_rect.height())
            painter.drawText(cat_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, category)

        painter.restore()

    def sizeHint(self, option, index):
        data = index.data(Qt.ItemDataRole.UserRole) or {}
        if data.get("is_header", False):
            return QSize(OVERLAY_WIDTH - 20, 26)
        return QSize(OVERLAY_WIDTH - 20, 42)


# ─── Raycast Desktop Overlay Widget ────────────────────────────────

class JarvisOverlay(QWidget):
    """
    Raycast-exact Windows desktop launcher and command palette.
    """

    def __init__(self):
        super().__init__()
        self.api_url = "http://127.0.0.1:8000"
        self.api_key = get("api_key", "jarvis-dev-key-change-in-production")
        self.stream_worker = None
        self.ai_mode = False
        self.registry = []
        self.cached_workspaces = []

        self._build_registry()
        self._setup_window()
        self._setup_ui()
        self._setup_animations()
        self._fetch_workspaces()

    def _build_registry(self):
        """Pre-populate comprehensive Windows apps, settings, actions, and tools."""
        self.registry = [
            # ── Applications ──
            {
                "id": "app_powershell",
                "title": "PowerShell",
                "shortcut": "Alt P",
                "sub": "",
                "category": "Application",
                "icon": ">_",
                "type": "app",
                "command": "powershell.exe",
                "keywords": ["powershell", "terminal", "shell", "pwsh", "cmd"],
            },
            {
                "id": "app_powerautomate",
                "title": "Power Automate",
                "shortcut": "",
                "sub": "",
                "category": "Application",
                "icon": "⚡",
                "type": "app",
                "command": "powerautomate.exe",
                "keywords": ["power automate", "flow", "rpa", "automation"],
            },
            {
                "id": "app_powerpoint",
                "title": "PowerPoint",
                "shortcut": "",
                "sub": "",
                "category": "Application",
                "icon": "P",
                "type": "app",
                "command": "powerpnt.exe",
                "keywords": ["powerpoint", "presentation", "slides", "office", "deck"],
            },
            {
                "id": "app_powershell_ise",
                "title": "Windows PowerShell ISE",
                "shortcut": "",
                "sub": "",
                "category": "Application",
                "icon": "ISE",
                "type": "app",
                "command": "powershell_ise.exe",
                "keywords": ["powershell ise", "script editor"],
            },
            {
                "id": "app_vscode",
                "title": "Visual Studio Code",
                "shortcut": "Alt C",
                "sub": "",
                "category": "Application",
                "icon": "{ }",
                "type": "app",
                "command": "code",
                "keywords": ["code", "vscode", "editor", "visual studio"],
            },
            {
                "id": "app_terminal",
                "title": "Windows Terminal",
                "shortcut": "Alt T",
                "sub": "",
                "category": "Application",
                "icon": ">_",
                "type": "app",
                "command": "wt.exe",
                "keywords": ["terminal", "wt", "console", "powershell"],
            },
            {
                "id": "app_explorer",
                "title": "File Explorer",
                "shortcut": "Alt E",
                "sub": "",
                "category": "Application",
                "icon": "📁",
                "type": "app",
                "command": "explorer.exe",
                "keywords": ["explorer", "files", "folder", "my computer"],
            },
            {
                "id": "app_notepad",
                "title": "Notepad",
                "shortcut": "Alt N",
                "sub": "",
                "category": "Application",
                "icon": "📝",
                "type": "app",
                "command": "notepad.exe",
                "keywords": ["notepad", "text", "notes", "editor"],
            },
            {
                "id": "app_taskmgr",
                "title": "Task Manager",
                "shortcut": "",
                "sub": "",
                "category": "Application",
                "icon": "📊",
                "type": "app",
                "command": "taskmgr.exe",
                "keywords": ["task manager", "processes", "performance", "kill", "cpu"],
            },
            {
                "id": "app_calc",
                "title": "Calculator",
                "shortcut": "",
                "sub": "",
                "category": "Application",
                "icon": "🧮",
                "type": "app",
                "command": "calc.exe",
                "keywords": ["calc", "calculator", "math"],
            },

            # ── Windows Settings ──
            {
                "id": "setting_power",
                "title": "Power & battery",
                "shortcut": "",
                "sub": "System",
                "category": "Windows Settings",
                "icon": "⏻",
                "type": "settings",
                "command": "ms-settings:powersleep",
                "keywords": ["power", "battery", "sleep", "energy", "system"],
            },
            {
                "id": "setting_apps_web",
                "title": "Apps for websites",
                "shortcut": "",
                "sub": "Apps",
                "category": "Windows Settings",
                "icon": "🔗",
                "type": "settings",
                "command": "ms-settings:appsforwebsites",
                "keywords": ["apps for websites", "web apps", "links", "default apps"],
            },
            {
                "id": "setting_display",
                "title": "Display & Graphics",
                "shortcut": "",
                "sub": "System",
                "category": "Windows Settings",
                "icon": "🖥",
                "type": "settings",
                "command": "ms-settings:display",
                "keywords": ["display", "screen", "resolution", "brightness", "monitors"],
            },
            {
                "id": "setting_bluetooth",
                "title": "Bluetooth & Devices",
                "shortcut": "",
                "sub": "Devices",
                "category": "Windows Settings",
                "icon": "ᛒ",
                "type": "settings",
                "command": "ms-settings:bluetooth",
                "keywords": ["bluetooth", "devices", "headphones", "mouse"],
            },
            {
                "id": "setting_network",
                "title": "Network & Internet",
                "shortcut": "",
                "sub": "Network",
                "category": "Windows Settings",
                "icon": "📶",
                "type": "settings",
                "command": "ms-settings:network",
                "keywords": ["network", "wifi", "internet", "ethernet", "ip"],
            },
            {
                "id": "setting_sound",
                "title": "Sound Settings",
                "shortcut": "",
                "sub": "System",
                "category": "Windows Settings",
                "icon": "🔊",
                "type": "settings",
                "command": "ms-settings:sound",
                "keywords": ["sound", "volume", "audio", "speaker", "mic"],
            },
            {
                "id": "setting_privacy",
                "title": "Privacy & Security",
                "shortcut": "",
                "sub": "Security",
                "category": "Windows Settings",
                "icon": "🛡",
                "type": "settings",
                "command": "ms-settings:privacy",
                "keywords": ["privacy", "security", "permissions", "camera"],
            },

            # ── System Actions ──
            {
                "id": "sys_diagnostics",
                "title": "System Diagnostics & Resources",
                "shortcut": "",
                "sub": "Diagnostics",
                "category": "System Action",
                "icon": "⚡",
                "type": "action",
                "command": "system_info",
                "keywords": ["system", "diagnostics", "cpu", "ram", "specs", "resources", "metrics"],
            },
            {
                "id": "sys_lock",
                "title": "Lock Workstation",
                "shortcut": "Alt L",
                "sub": "Security",
                "category": "System Action",
                "icon": "🔒",
                "type": "action",
                "command": "rundll32.exe user32.dll,LockWorkStation",
                "keywords": ["lock", "sign out", "screen"],
            },
        ]

    def _setup_window(self):
        """Configure frameless, always-on-top, centered overlay window."""
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(OVERLAY_WIDTH, OVERLAY_HEIGHT)

        # Center horizontally, positioned in upper 1/3 of primary screen
        screen = QApplication.primaryScreen().geometry()
        x = (screen.width() - OVERLAY_WIDTH) // 2
        y = max(60, (screen.height() - OVERLAY_HEIGHT) // 3)
        self.move(x, y)

    def _setup_ui(self):
        """Construct the exact Raycast layout."""
        self.container = QFrame(self)
        self.container.setFixedSize(OVERLAY_WIDTH, OVERLAY_HEIGHT)
        self.container.setStyleSheet(f"""
            QFrame {{
                background-color: {BG_WINDOW};
                border-radius: {CORNER_RADIUS}px;
                border: 1px solid {BORDER_WINDOW};
            }}
        """)

        main_layout = QVBoxLayout(self.container)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ── 1. Top Search Bar ──
        search_frame = QFrame()
        search_frame.setFixedHeight(56)
        search_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {BG_SEARCH};
                border-top-left-radius: {CORNER_RADIUS}px;
                border-top-right-radius: {CORNER_RADIUS}px;
                border-bottom: 1px solid {BORDER_WINDOW};
            }}
        """)
        search_layout = QHBoxLayout(search_frame)
        search_layout.setContentsMargins(18, 0, 18, 0)
        search_layout.setSpacing(14)

        # Raycast App Icon Glyph (left)
        self.app_icon = QLabel("Ω")
        self.app_icon.setFont(QFont("Segoe UI", 12, QFont.Weight.DemiBold))
        self.app_icon.setFixedSize(28, 28)
        self.app_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.app_icon.setStyleSheet(f"""
            QLabel {{
                color: {TEXT_WHITE};
                background-color: {BG_ICON_TILE};
                border: 1px solid {BORDER_WINDOW};
                border-radius: 7px;
            }}
        """)
        search_layout.addWidget(self.app_icon)

        # Main Input Field
        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("Search for apps and commands…")
        self.input_field.setFont(QFont("Segoe UI", 12))
        self.input_field.setStyleSheet(f"""
            QLineEdit {{
                color: {TEXT_WHITE};
                background: transparent;
                border: none;
                padding: 0;
                selection-background-color: {BG_ROW_SELECTED};
            }}
            QLineEdit::placeholder {{
                color: {TEXT_MUTED};
            }}
        """)
        self.input_field.textChanged.connect(self._on_search_changed)
        self.input_field.returnPressed.connect(self._on_enter_pressed)
        search_layout.addWidget(self.input_field, stretch=1)

        # Right "Ask AI Tab" Pill Widget
        self.ask_ai_widget = QFrame()
        self.ask_ai_widget.setStyleSheet("background: transparent; border: none;")
        ai_pill_layout = QHBoxLayout(self.ask_ai_widget)
        ai_pill_layout.setContentsMargins(0, 0, 0, 0)
        ai_pill_layout.setSpacing(6)

        self.ask_ai_label = QLabel("Ask AI")
        self.ask_ai_label.setFont(QFont("Segoe UI", 9))
        self.ask_ai_label.setStyleSheet(f"color: {TEXT_SECONDARY}; background: transparent; border: none;")
        ai_pill_layout.addWidget(self.ask_ai_label)

        self.tab_pill = QLabel("Tab")
        self.tab_pill.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        self.tab_pill.setStyleSheet(f"""
            QLabel {{
                color: {TEXT_SECONDARY};
                background-color: {BG_PILL};
                border: 1px solid {BORDER_PILL};
                border-radius: 4px;
                padding: 2px 6px;
            }}
        """)
        ai_pill_layout.addWidget(self.tab_pill)

        search_layout.addWidget(self.ask_ai_widget)
        main_layout.addWidget(search_frame)

        # ── 2. Stacked Content Area (List vs AI Stream) ──
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("background: transparent; border: none;")

        # Page 0: Raycast Results List
        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet(f"""
            QListWidget {{
                background-color: {BG_WINDOW};
                border: none;
                outline: none;
                padding: 6px 0;
                border-bottom-left-radius: {CORNER_RADIUS}px;
                border-bottom-right-radius: {CORNER_RADIUS}px;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: 6px 4px 6px 0;
            }}
            QScrollBar::handle:vertical {{
                background: {BORDER_WINDOW};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0;
            }}
        """)
        self.list_widget.setItemDelegate(RaycastItemDelegate(self.list_widget))
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        self.stack.addWidget(self.list_widget)

        # Page 1: AI Chat / Markdown Stream View
        self.ai_view_frame = QFrame()
        self.ai_view_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {BG_WINDOW};
                border: none;
                border-bottom-left-radius: {CORNER_RADIUS}px;
                border-bottom-right-radius: {CORNER_RADIUS}px;
            }}
        """)
        ai_layout = QVBoxLayout(self.ai_view_frame)
        ai_layout.setContentsMargins(20, 16, 20, 16)
        ai_layout.setSpacing(12)

        self.ai_query_label = QLabel("")
        self.ai_query_label.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        self.ai_query_label.setStyleSheet(f"color: {TEXT_WHITE}; background: transparent; border: none;")
        ai_layout.addWidget(self.ai_query_label)

        self.ai_response_text = QTextEdit()
        self.ai_response_text.setReadOnly(True)
        self.ai_response_text.setFont(QFont("Segoe UI", 10))
        self.ai_response_text.setStyleSheet(f"""
            QTextEdit {{
                color: {TEXT_PRIMARY};
                background-color: #151518;
                border: 1px solid {BORDER_WINDOW};
                border-radius: 8px;
                padding: 12px;
                line-height: 1.5;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 6px;
            }}
            QScrollBar::handle:vertical {{
                background: {BORDER_WINDOW};
                border-radius: 3px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0;
            }}
        """)
        ai_layout.addWidget(self.ai_response_text, stretch=1)

        self.stack.addWidget(self.ai_view_frame)
        main_layout.addWidget(self.stack, stretch=1)

        # Populate initial default list
        self._populate_list("")

    def _setup_animations(self):
        """Smooth fade-in animation using native window opacity."""
        self.fade_anim = QPropertyAnimation(self, b"windowOpacity")
        self.fade_anim.setDuration(120)
        self.fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _fetch_workspaces(self):
        """Fetch workspaces from backend."""
        try:
            res = requests.get(
                f"{self.api_url}/workspaces/",
                headers={"X-API-Key": self.api_key},
                timeout=2,
            )
            if res.status_code == 200:
                data = res.json().get("workspaces") or []
                self.cached_workspaces = [
                    {
                        "id": f"ws_{w.get('name')}",
                        "title": f"{str(w.get('name', '')).capitalize()} Workspace",
                        "shortcut": "",
                        "sub": " · ".join(w.get("apps") or []) or (w.get("description") or "Workspace"),
                        "category": "Workspace",
                        "icon": "⊞",
                        "type": "workspace",
                        "command": f"launch workspace {w.get('name')}",
                        "keywords": [w.get("name", ""), "workspace"] + (w.get("apps") or []),
                    }
                    for w in data
                ]
                self._populate_list(self.input_field.text())
        except Exception:
            pass

    def _populate_list(self, query: str):
        """Filter items and group them under section headers."""
        self.list_widget.clear()
        q = query.strip().lower()

        # Combine registry items and dynamic workspaces
        all_items = self.registry + self.cached_workspaces

        # Filter items
        matched = []
        for item in all_items:
            if not q:
                matched.append(item)
                continue

            title_match = q in item["title"].lower()
            keyword_match = any(q in kw.lower() for kw in item.get("keywords", []))
            category_match = q in item["category"].lower()

            if title_match or keyword_match or category_match:
                # Rank title matches first
                score = 0
                if item["title"].lower().startswith(q):
                    score += 10
                elif title_match:
                    score += 5
                matched.append((score, item))

        if q:
            matched.sort(key=lambda x: x[0], reverse=True)
            filtered_items = [x[1] for x in matched]
        else:
            filtered_items = matched

        # If user is typing and no exact items or wants AI:
        if q and not filtered_items:
            # Dynamic Ask AI item
            ai_item = {
                "id": "dynamic_ai",
                "title": f"Ask Omega: '{query}'",
                "shortcut": "Tab",
                "sub": "AI Assistant",
                "category": "Ask AI",
                "icon": "✦",
                "type": "ai",
                "command": query,
            }
            filtered_items = [ai_item]

        # Group by category (e.g. Results, Windows Settings, Workspaces, Files)
        results_group = []
        settings_group = []
        workspaces_group = []
        files_group = []

        for item in filtered_items:
            cat = item.get("category", "")
            if cat == "Windows Settings":
                settings_group.append(item)
            elif cat == "Workspace":
                workspaces_group.append(item)
            elif cat == "File":
                files_group.append(item)
            else:
                results_group.append(item)

        # ── Append grouped sections ──
        if results_group:
            self._add_header("Results")
            for item in results_group:
                self._add_item(item)

        if settings_group:
            self._add_header("Windows Settings" if not results_group else "Settings")
            for item in settings_group:
                self._add_item(item)

        if workspaces_group:
            self._add_header("Workspaces")
            for item in workspaces_group:
                self._add_item(item)

        if files_group:
            self._add_header("Files")
            for item in files_group:
                self._add_item(item)

        # Select the first non-header item
        self._select_first_selectable()

    def _add_header(self, title: str):
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, {"is_header": True, "title": title})
        item.setFlags(Qt.ItemFlag.NoItemFlags)  # Non-selectable
        self.list_widget.addItem(item)

    def _add_item(self, data: dict):
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, data)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        self.list_widget.addItem(item)

    def _select_first_selectable(self):
        for i in range(self.list_widget.count()):
            it = self.list_widget.item(i)
            data = it.data(Qt.ItemDataRole.UserRole) or {}
            if not data.get("is_header", False):
                self.list_widget.setCurrentRow(i)
                break

    def _on_search_changed(self, text: str):
        if self.ai_mode:
            return
        self._populate_list(text)

    def _on_enter_pressed(self):
        if self.ai_mode:
            q = self.input_field.text().strip()
            if q:
                self._start_ai_stream(q)
            return

        current_item = self.list_widget.currentItem()
        if not current_item:
            q = self.input_field.text().strip()
            if q:
                self._start_ai_stream(q)
            return

        data = current_item.data(Qt.ItemDataRole.UserRole) or {}
        if data.get("is_header"):
            return

        self._execute_item(data)

    def _on_item_clicked(self, item: QListWidgetItem):
        data = item.data(Qt.ItemDataRole.UserRole) or {}
        if not data.get("is_header"):
            self._execute_item(data)

    def _execute_item(self, data: dict):
        """Execute selected application, setting URI, action, or workspace."""
        item_type = data.get("type", "")
        cmd = data.get("command", "")

        logger.info(f"Executing: {data.get('title')} ({item_type}: {cmd})")

        if item_type == "app":
            try:
                subprocess.Popen(cmd, shell=True)
                self.animate_hide()
            except Exception as e:
                logger.error(f"Failed to start app: {e}")
                self._start_ai_stream(f"Failed to start {data.get('title')}: {e}")

        elif item_type == "settings":
            try:
                os.startfile(cmd)
                self.animate_hide()
            except Exception as e:
                logger.error(f"Failed to open settings: {e}")

        elif item_type == "workspace":
            ws_name = data.get("title", "").replace(" Workspace", "").strip().lower()
            try:
                res = requests.post(
                    f"{self.api_url}/workspaces/{ws_name}/launch",
                    headers={"X-API-Key": self.api_key},
                    timeout=3,
                )
                self.animate_hide()
            except Exception:
                subprocess.Popen(f"explorer.exe", shell=True)
                self.animate_hide()

        elif item_type == "action":
            if cmd == "system_info":
                self._fetch_system_diagnostics()
            else:
                try:
                    subprocess.Popen(cmd, shell=True)
                    self.animate_hide()
                except Exception as e:
                    logger.error(f"Action error: {e}")

        elif item_type == "ai":
            self._start_ai_stream(cmd)

    def _fetch_system_diagnostics(self):
        """Display system diagnostics inline."""
        self.stack.setCurrentIndex(1)
        self.ai_query_label.setText("System Diagnostics & Resource Telemetry")
        try:
            res = requests.get(
                f"{self.api_url}/actions/system-info",
                headers={"X-API-Key": self.api_key},
                timeout=4,
            )
            if res.status_code == 200:
                info = res.json()
                text = (
                    f"CPU Load: {info.get('cpu_percent', 0)}%\n"
                    f"RAM Usage: {info.get('ram_used_gb', 0)} / {info.get('ram_total_gb', 0)} GB ({info.get('ram_percent', 0)}%)\n"
                    f"Disk Usage: {info.get('disk_percent', 0)}%\n\n"
                    f"Top Active Processes:\n"
                )
                for p in info.get("top_processes", []):
                    text += f" • {p.get('name')}: CPU {p.get('cpu', 0)}% | RAM {p.get('mem', 0)}%\n"
                self.ai_response_text.setPlainText(text)
            else:
                self._start_ai_stream("System resources check")
        except Exception:
            self._start_ai_stream("System resources check")

    def _start_ai_stream(self, query: str):
        """Stream conversational AI response from Ollama/FastAPI."""
        self.stack.setCurrentIndex(1)
        self.ai_mode = True
        self.ai_query_label.setText(f"✦ Omega: {query}")
        self.ai_response_text.clear()
        self.ask_ai_label.setText("Search")
        self.tab_pill.setText("Esc")

        self.stream_worker = StreamWorker(query, self.api_url, self.api_key)
        self.stream_worker.token_received.connect(self._on_stream_token)
        self.stream_worker.stream_finished.connect(self._on_stream_done)
        self.stream_worker.stream_error.connect(self._on_stream_error)
        self.stream_worker.start()

    def _on_stream_token(self, token: str):
        cursor = self.ai_response_text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(token)
        self.ai_response_text.setTextCursor(cursor)
        self.ai_response_text.ensureCursorVisible()

    def _on_stream_done(self):
        pass

    def _on_stream_error(self, err: str):
        self.ai_response_text.setPlainText(f"Error: {err}")

    def keyPressEvent(self, event):
        """Keyboard navigation: Up/Down skips headers, Tab switches Ask AI, Esc closes/exits."""
        key = event.key()

        if key == Qt.Key.Key_Escape:
            if self.stack.currentIndex() != 0 or self.ai_mode:
                self.stack.setCurrentIndex(0)
                self.ai_mode = False
                self.ask_ai_label.setText("Ask AI")
                self.tab_pill.setText("Tab")
                self._populate_list(self.input_field.text())
            elif self.input_field.text():
                self.input_field.clear()
            else:
                self.animate_hide()

        elif key == Qt.Key.Key_Tab:
            if not self.ai_mode:
                q = self.input_field.text().strip()
                if q:
                    self._start_ai_stream(q)
                else:
                    self.input_field.setPlaceholderText("Ask Omega AI anything…")
                    self.ai_mode = True
                    self.ask_ai_label.setText("Search")
                    self.tab_pill.setText("Esc")
            else:
                self.stack.setCurrentIndex(0)
                self.ai_mode = False
                self.ask_ai_label.setText("Ask AI")
                self.tab_pill.setText("Tab")
                self._populate_list(self.input_field.text())

        elif key == Qt.Key.Key_Down:
            if self.stack.currentIndex() == 0:
                cur = self.list_widget.currentRow()
                for next_row in range(cur + 1, self.list_widget.count()):
                    it = self.list_widget.item(next_row)
                    data = it.data(Qt.ItemDataRole.UserRole) or {}
                    if not data.get("is_header", False):
                        self.list_widget.setCurrentRow(next_row)
                        break

        elif key == Qt.Key.Key_Up:
            if self.stack.currentIndex() == 0:
                cur = self.list_widget.currentRow()
                for prev_row in range(cur - 1, -1, -1):
                    it = self.list_widget.item(prev_row)
                    data = it.data(Qt.ItemDataRole.UserRole) or {}
                    if not data.get("is_header", False):
                        self.list_widget.setCurrentRow(prev_row)
                        break

        else:
            super().keyPressEvent(event)

    def animate_show(self):
        """Display window with 120ms fade-in."""
        self._hiding = False
        self.fade_anim.stop()

        screen = QApplication.primaryScreen().geometry()
        x = (screen.width() - OVERLAY_WIDTH) // 2
        y = max(60, (screen.height() - OVERLAY_HEIGHT) // 3)
        self.move(x, y)

        self.stack.setCurrentIndex(0)
        self.ai_mode = False
        self.ask_ai_label.setText("Ask AI")
        self.tab_pill.setText("Tab")
        self.input_field.clear()
        self.input_field.setPlaceholderText("Search for apps and commands…")
        self._populate_list("")

        self.setWindowOpacity(0.0)
        self.show()
        self.activateWindow()
        self.input_field.setFocus()

        self.fade_anim.setStartValue(0.0)
        self.fade_anim.setEndValue(1.0)
        self.fade_anim.start()

    def animate_hide(self):
        """Fade out and hide."""
        self._hiding = True
        # Stop any in-progress animation cleanly
        self.fade_anim.stop()
        # Disconnect all previous _do_hide connections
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
        # If currently hiding (mid-fade-out), cancel and show immediately
        if getattr(self, '_hiding', False):
            self.fade_anim.stop()
            self._do_hide()
            self.animate_show()
        elif self.isVisible():
            self.animate_hide()
        else:
            self.animate_show()


# ─── Entry Point ───────────────────────────────────────────────────

def start_overlay():
    """Start the Raycast desktop overlay application."""
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    overlay = JarvisOverlay()

    try:
        import keyboard

        def on_hotkey():
            QTimer.singleShot(0, overlay.toggle)

        keyboard.add_hotkey("ctrl+space", on_hotkey, suppress=True)
        logger.info("Global hotkey registered: Ctrl+Space")
    except Exception as e:
        logger.warning(f"Global hotkey note: {e}")

    overlay.animate_show()
    print("[Overlay] Raycast desktop overlay started. Press Ctrl+Space to toggle.")
    sys.exit(app.exec())


if __name__ == "__main__":
    start_overlay()
