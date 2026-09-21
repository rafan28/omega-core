"""
Omega Core - Desktop Overlay.

Three-panel glassmorphic Windows launcher:
  Compact mode  : single centered search bar
  Expanded mode : sidebar | results | detail panel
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
    QSizePolicy,
)
from PyQt6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve,
    pyqtSignal, QThread, QSize, QRect,
)
from PyQt6.QtGui import (
    QFont, QColor, QPainter, QBrush, QPen,
    QTextCursor, QLinearGradient, QPainterPath, QFontMetrics,
)
from jarvis.config import get
from jarvis.logger import setup_logger

logger = setup_logger("jarvis.overlay")

# ---- Dimensions ----
COMPACT_W  = 680
COMPACT_H  = 62
EXPANDED_W = 900
EXPANDED_H = 560
CORNER     = 16
SIDEBAR_W  = 180
DETAIL_W   = 258

CATEGORIES = [
    ("all",       "All Results",  "[+]"),
    ("app",       "Applications", "[>]"),
    ("file",      "Files",        "[f]"),
    ("folder",    "Folders",      "[d]"),
    ("settings",  "Commands",     "[=]"),
    ("workspace", "Workspaces",   "[w]"),
    ("ai",        "AI / Ask",     "[*]"),
]
CAT_ORDER = [c[0] for c in CATEGORIES]


# ---- Streaming worker ----
class StreamWorker(QThread):
    token_received  = pyqtSignal(str)
    stream_finished = pyqtSignal()
    stream_error    = pyqtSignal(str)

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
                stream=True, timeout=60,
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


# ---- Sidebar category item ----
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
        layout.setSpacing(8)

        self.icon_lbl = QLabel(icon)
        self.icon_lbl.setFixedWidth(26)
        self.icon_lbl.setFont(QFont("Segoe UI", 9))
        layout.addWidget(self.icon_lbl)

        self.name_lbl = QLabel(label)
        self.name_lbl.setFont(QFont("Segoe UI", 9))
        layout.addWidget(self.name_lbl, stretch=1)

        self.count_lbl = QLabel(str(count) if count else "")
        self.count_lbl.setFont(QFont("Segoe UI", 8))
        self.count_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.count_lbl.setFixedSize(24, 16)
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
            bg = "rgba(59,111,240,0.32)"; fg = "rgba(150,190,255,1)"
            cbg = "rgba(59,111,240,0.55)"; cfg = "white"; bd = "rgba(59,111,240,0.45)"
        elif self._hover:
            bg = "rgba(255,255,255,0.06)"; fg = "rgba(210,220,240,1)"
            cbg = "rgba(255,255,255,0.09)"; cfg = "rgba(180,190,210,1)"; bd = "transparent"
        else:
            bg = "transparent"; fg = "rgba(120,132,162,1)"
            cbg = "rgba(255,255,255,0.07)"; cfg = "rgba(110,122,152,1)"; bd = "transparent"

        self.setStyleSheet(
            f"SidebarItem{{background:{bg};border-radius:8px;border:1px solid {bd};}}"
        )
        self.icon_lbl.setStyleSheet(f"color:{fg};background:transparent;")
        self.name_lbl.setStyleSheet(f"color:{fg};background:transparent;")
        self.count_lbl.setStyleSheet(
            f"color:{cfg};background:{cbg};border-radius:8px;padding:0 3px;"
        )

    def enterEvent(self, e): self._hover = True;  self._update_style()
    def leaveEvent(self, e): self._hover = False; self._update_style()
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.cat_id)


# ---- Result row delegate ----
class ResultDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        data      = index.data(Qt.ItemDataRole.UserRole) or {}
        is_header = data.get("is_header", False)
        rect      = option.rect

        if is_header:
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
            painter.setPen(QColor(75, 88, 120))
            hr = QRect(rect.left()+10, rect.top()+6, rect.width()-20, rect.height()-6)
            painter.drawText(hr, Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft,
                             data.get("title",""))
            painter.restore()
            return

        is_sel = bool(option.state & QStyle.StateFlag.State_Selected)
        is_hov = bool(option.state & QStyle.StateFlag.State_MouseOver)
        rr     = rect.adjusted(6, 2, -6, -2)

        if is_sel or is_hov:
            path = QPainterPath()
            path.addRoundedRect(float(rr.x()), float(rr.y()), float(rr.width()), float(rr.height()), 8, 8)
            col = QColor(59,111,240,50) if is_sel else QColor(255,255,255,10)
            painter.fillPath(path, QBrush(col))

        icon  = data.get("icon","*")
        title = data.get("title","")
        sc    = data.get("shortcut","")
        cat   = data.get("category","")

        ih = 28
        iy = rr.top() + (rr.height()-ih)//2
        ib = QRect(rr.left()+8, iy, ih, ih)
        painter.setBrush(QBrush(QColor(40,52,86,150)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(ib, 7, 7)
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        painter.setPen(QColor(255,255,255) if is_sel else QColor(200,210,235))
        painter.drawText(ib, Qt.AlignmentFlag.AlignCenter, icon)

        tx = ib.right() + 10
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Medium if is_sel else QFont.Weight.Normal))
        painter.setPen(QColor(235,242,255) if is_sel else QColor(200,212,235))
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(title)
        painter.drawText(QRect(tx, rr.top(), tw+4, rr.height()),
                         Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft, title)
        tx += tw + 10

        if sc and is_sel:
            painter.setFont(QFont("Segoe UI", 8))
            sfm = painter.fontMetrics()
            sw  = sfm.horizontalAdvance(sc)+12; sh = 18
            sy  = rr.top()+(rr.height()-sh)//2
            sr  = QRect(tx, sy, sw, sh)
            painter.setBrush(QBrush(QColor(255,255,255,18)))
            painter.setPen(QPen(QColor(255,255,255,28), 1))
            painter.drawRoundedRect(sr, 4, 4)
            painter.setPen(QColor(140,155,190))
            painter.drawText(sr, Qt.AlignmentFlag.AlignCenter, sc)
            tx += sw + 8

        if is_sel:
            ar = QRect(rr.right()-72, rr.top()+(rr.height()-18)//2, 60, 18)
            painter.setBrush(QBrush(QColor(59,111,240)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(ar, 5, 5)
            painter.setFont(QFont("Segoe UI", 8))
            painter.setPen(QColor(255,255,255))
            painter.drawText(ar, Qt.AlignmentFlag.AlignCenter, "Enter")

        if cat:
            painter.setFont(QFont("Segoe UI", 8))
            painter.setPen(QColor(75,88,120))
            painter.drawText(QRect(rr.right()-115, rr.top(), 108, rr.height()),
                             Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignRight, cat)
        painter.restore()

    def sizeHint(self, option, index):
        data = index.data(Qt.ItemDataRole.UserRole) or {}
        return QSize(400, 26 if data.get("is_header") else 44)


# ---- Detail panel ----
class DetailPanel(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background:transparent;border:none;")
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0,8,0,8)
        lay.setSpacing(0)

        pin_r = QHBoxLayout(); pin_r.addStretch()
        pin = QLabel("Pin"); pin.setFont(QFont("Segoe UI",8))
        pin.setStyleSheet("color:rgba(85,100,138,0.7);background:transparent;padding-right:12px;")
        pin_r.addWidget(pin); lay.addLayout(pin_r)

        self.icon_lbl = QLabel("*")
        self.icon_lbl.setFont(QFont("Segoe UI", 26, QFont.Weight.Bold))
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_lbl.setFixedHeight(48)
        self.icon_lbl.setStyleSheet("color:rgba(180,200,255,1);background:transparent;")
        lay.addWidget(self.icon_lbl)

        self.name_lbl = QLabel("")
        self.name_lbl.setFont(QFont("Segoe UI",11,QFont.Weight.DemiBold))
        self.name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name_lbl.setWordWrap(True)
        self.name_lbl.setStyleSheet("color:rgba(215,225,255,1);background:transparent;")
        lay.addWidget(self.name_lbl)

        self.type_lbl = QLabel("")
        self.type_lbl.setFont(QFont("Segoe UI",9))
        self.type_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.type_lbl.setStyleSheet("color:rgba(85,100,138,1);background:transparent;margin-bottom:6px;")
        lay.addWidget(self.type_lbl)

        lay.addWidget(self._sep())
        self.act_lay = QVBoxLayout()
        self.act_lay.setContentsMargins(8,6,8,6)
        self.act_lay.setSpacing(2)
        lay.addLayout(self.act_lay)
        lay.addWidget(self._sep())

        self.meta_lay = QVBoxLayout()
        self.meta_lay.setContentsMargins(12,8,12,8)
        self.meta_lay.setSpacing(5)
        lay.addLayout(self.meta_lay)
        lay.addWidget(self._sep())

        tip_frame = QFrame()
        tip_frame.setStyleSheet(
            "QFrame{background:rgba(59,111,240,0.07);border-radius:10px;"
            "border:1px solid rgba(59,111,240,0.18);margin:8px;}"
        )
        tip_lay = QVBoxLayout(tip_frame)
        tip_lay.setContentsMargins(10,8,10,8); tip_lay.setSpacing(3)
        tip_h = QHBoxLayout()
        tip_ico = QLabel("*"); tip_ico.setFont(QFont("Segoe UI",9))
        tip_ico.setStyleSheet("background:transparent;color:rgba(100,160,255,1);")
        tip_h.addWidget(tip_ico)
        tip_title = QLabel("Try natural language"); tip_title.setFont(QFont("Segoe UI",8,QFont.Weight.DemiBold))
        tip_title.setStyleSheet("color:rgba(130,160,215,1);background:transparent;")
        tip_h.addWidget(tip_title); tip_h.addStretch()
        tip_lay.addLayout(tip_h)
        self.tip1 = QLabel(""); self.tip2 = QLabel("")
        for t in (self.tip1, self.tip2):
            t.setFont(QFont("Segoe UI",8))
            t.setStyleSheet("color:rgba(90,115,160,1);background:transparent;padding-left:4px;")
            tip_lay.addWidget(t)
        lay.addWidget(tip_frame)
        lay.addStretch()

    def _sep(self):
        f = QFrame(); f.setFixedHeight(1)
        f.setStyleSheet("background:rgba(255,255,255,0.06);margin:0 8px;")
        return f

    def _clr(self, lay):
        while lay.count():
            ch = lay.takeAt(0)
            if ch.widget(): ch.widget().deleteLater()

    def _action_row(self, icon, label, shortcut="", primary=False):
        row = QFrame(); row.setFixedHeight(34)
        row.setCursor(Qt.CursorShape.PointingHandCursor)
        n = "rgba(59,111,240,0.72)" if primary else "transparent"
        h = "rgba(59,111,240,0.88)" if primary else "rgba(255,255,255,0.07)"
        row.setStyleSheet(f"QFrame{{background:{n};border-radius:8px;}}QFrame:hover{{background:{h};}}")
        rl = QHBoxLayout(row); rl.setContentsMargins(8,0,8,0); rl.setSpacing(6)
        il = QLabel(icon); il.setFont(QFont("Segoe UI",10)); il.setFixedWidth(18)
        il.setStyleSheet(f"color:{'white' if primary else 'rgba(130,150,195,1)'};background:transparent;")
        rl.addWidget(il)
        ll = QLabel(label)
        ll.setFont(QFont("Segoe UI",9,QFont.Weight.Medium if primary else QFont.Weight.Normal))
        ll.setStyleSheet(f"color:{'white' if primary else 'rgba(195,208,235,1)'};background:transparent;")
        rl.addWidget(ll, stretch=1)
        if shortcut:
            sl = QLabel(shortcut); sl.setFont(QFont("Segoe UI",8))
            sl.setStyleSheet("color:rgba(140,160,205,0.8);background:rgba(255,255,255,0.08);"
                             "border:1px solid rgba(255,255,255,0.12);border-radius:4px;padding:1px 5px;")
            rl.addWidget(sl)
        return row

    def _meta_row(self, key, value):
        rl = QHBoxLayout()
        kl = QLabel(key); kl.setFont(QFont("Segoe UI",8)); kl.setFixedWidth(60)
        kl.setStyleSheet("color:rgba(75,90,125,1);background:transparent;")
        rl.addWidget(kl)
        vl = QLabel(value); vl.setFont(QFont("Segoe UI",8))
        vl.setStyleSheet("color:rgba(150,165,200,1);background:transparent;")
        fm = QFontMetrics(vl.font())
        vl.setText(fm.elidedText(value, Qt.TextElideMode.ElideMiddle, DETAIL_W-80))
        vl.setToolTip(value)
        rl.addWidget(vl, stretch=1)
        return rl

    def update_detail(self, data):
        itype = data.get("type","")
        self.icon_lbl.setText(data.get("icon","*"))
        self.name_lbl.setText(data.get("title",""))
        self.type_lbl.setText(data.get("category",""))
        self._clr(self.act_lay)

        if itype == "app":
            self.act_lay.addWidget(self._action_row("->", "Open", data.get("shortcut",""), primary=True))
            self.act_lay.addWidget(self._action_row("[]", "Open new window"))
            self.act_lay.addWidget(self._action_row("o>", "Open recent project", ">"))
            self.act_lay.addWidget(self._action_row("+", "Open with..."))
        elif itype in ("settings","action"):
            self.act_lay.addWidget(self._action_row("->", "Open", data.get("shortcut",""), primary=True))
        elif itype == "workspace":
            self.act_lay.addWidget(self._action_row(">>", "Launch Workspace", data.get("shortcut",""), primary=True))
        elif itype in ("file","folder"):
            self.act_lay.addWidget(self._action_row("->", "Open", "", primary=True))
            self.act_lay.addWidget(self._action_row("c>", "Copy path"))
            self.act_lay.addWidget(self._action_row("d>", "Show in Explorer"))
        elif itype == "ai":
            self.act_lay.addWidget(self._action_row("*", "Ask Omega AI", "", primary=True))
        else:
            self.act_lay.addWidget(self._action_row("->", "Open", "", primary=True))

        self._clr(self.meta_lay)
        if itype == "app":
            self.meta_lay.addLayout(self._meta_row("Publisher", data.get("publisher","Microsoft")))
            self.meta_lay.addLayout(self._meta_row("Path", data.get("command","--")))
            self.meta_lay.addLayout(self._meta_row("Type", "Application"))
        elif itype in ("settings","action"):
            self.meta_lay.addLayout(self._meta_row("Category", data.get("sub","System")))
            self.meta_lay.addLayout(self._meta_row("Type", "Windows Setting"))
        elif itype == "workspace":
            self.meta_lay.addLayout(self._meta_row("Apps", data.get("sub","--")))
            self.meta_lay.addLayout(self._meta_row("Type", "Workspace"))
        elif itype in ("file","folder"):
            self.meta_lay.addLayout(self._meta_row("Path", data.get("command","--")))
            self.meta_lay.addLayout(self._meta_row("Type", data.get("category","")))

        tl = data.get("title","").lower()
        if itype == "app":
            self.tip1.setText(f'"{tl} and terminal"'); self.tip2.setText('"show my coding workspace"')
        elif itype == "workspace":
            self.tip1.setText(f'"launch {tl}"'); self.tip2.setText(f'"resume {tl} project"')
        elif itype == "ai":
            self.tip1.setText('"summarize my work today"'); self.tip2.setText('"what was I working on?"')
        else:
            self.tip1.setText('"open settings"'); self.tip2.setText('"show system resources"')

    def clear(self):
        self.icon_lbl.setText("O"); self.name_lbl.setText("Omega")
        self.type_lbl.setText("Your personal AI layer")
        self._clr(self.act_lay); self._clr(self.meta_lay)
        self.tip1.setText('"open vscode and terminal"')
        self.tip2.setText('"show my coding workspace"')


# ---- Glass container ----
class GlassFrame(QFrame):
    def __init__(self, radius=16, parent=None):
        super().__init__(parent); self.radius = radius

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(1,1,-1,-1)
        path = QPainterPath()
        path.addRoundedRect(float(r.x()), float(r.y()), float(r.width()), float(r.height()),
                            float(self.radius), float(self.radius))
        g = QLinearGradient(0, 0, 0, r.height())
        g.setColorAt(0.0, QColor(28, 36, 60, 232))
        g.setColorAt(1.0, QColor(16, 22, 42, 242))
        p.fillPath(path, QBrush(g))
        p.setPen(QPen(QColor(255,255,255,22), 1))
        p.drawPath(path)
        super().paintEvent(event)


# ---- Main overlay ----
class JarvisOverlay(QWidget):
    def __init__(self):
        super().__init__()
        self.api_url = "http://127.0.0.1:8000"
        self.api_key = get("api_key", "jarvis-dev-key-change-in-production")
        self.stream_worker = None
        self.ai_mode   = False
        self.registry  = []
        self.cached_workspaces = []
        self._hiding   = False
        self._expanded = False
        self._active_cat = "all"
        self._all_results = []
        self._build_registry()
        self._setup_window()
        self._build_ui()
        self._setup_animations()
        self._fetch_workspaces()

    def _build_registry(self):
        self.registry = [
            {"id":"app_vscode",   "title":"Visual Studio Code","shortcut":"Alt C","sub":"","category":"Application","icon":"{}","type":"app","command":"code",          "publisher":"Microsoft", "keywords":["code","vscode","editor","visual studio","vs code"]},
            {"id":"app_term",     "title":"Windows Terminal",  "shortcut":"Alt T","sub":"","category":"Application","icon":">_","type":"app","command":"wt.exe",         "publisher":"Microsoft", "keywords":["terminal","wt","console","cmd"]},
            {"id":"app_psh",      "title":"PowerShell",        "shortcut":"Alt P","sub":"","category":"Application","icon":">_","type":"app","command":"powershell.exe","publisher":"Microsoft", "keywords":["powershell","ps","shell","pwsh"]},
            {"id":"app_explorer", "title":"File Explorer",     "shortcut":"Alt E","sub":"","category":"Application","icon":"[F]","type":"app","command":"explorer.exe",  "publisher":"Microsoft", "keywords":["explorer","files","folder","my computer"]},
            {"id":"app_notepad",  "title":"Notepad",           "shortcut":"Alt N","sub":"","category":"Application","icon":"[N]","type":"app","command":"notepad.exe",   "publisher":"Microsoft", "keywords":["notepad","text","editor","notes"]},
            {"id":"app_spotify",  "title":"Spotify",           "shortcut":"",    "sub":"","category":"Application","icon":"[S]","type":"app","command":"spotify.exe",   "publisher":"Spotify AB","keywords":["spotify","music","player"]},
            {"id":"app_chrome",   "title":"Chrome",            "shortcut":"",    "sub":"","category":"Application","icon":"[C]","type":"app","command":"chrome.exe",    "publisher":"Google",    "keywords":["chrome","browser","google","web"]},
            {"id":"app_discord",  "title":"Discord",           "shortcut":"",    "sub":"","category":"Application","icon":"[D]","type":"app","command":"discord.exe",   "publisher":"Discord",   "keywords":["discord","chat","voice","gaming"]},
            {"id":"app_taskmgr",  "title":"Task Manager",      "shortcut":"",    "sub":"","category":"Application","icon":"[T]","type":"app","command":"taskmgr.exe",   "publisher":"Microsoft", "keywords":["task manager","processes","cpu","ram","kill"]},
            {"id":"app_calc",     "title":"Calculator",        "shortcut":"",    "sub":"","category":"Application","icon":"[=]","type":"app","command":"calc.exe",      "publisher":"Microsoft", "keywords":["calc","calculator","math"]},
            {"id":"app_paint",    "title":"Paint",             "shortcut":"",    "sub":"","category":"Application","icon":"[P]","type":"app","command":"mspaint.exe",   "publisher":"Microsoft", "keywords":["paint","image","drawing"]},
            {"id":"app_snip",     "title":"Snipping Tool",     "shortcut":"",    "sub":"","category":"Application","icon":"[X]","type":"app","command":"SnippingTool.exe","publisher":"Microsoft","keywords":["snip","screenshot","capture"]},
            {"id":"cmd_settings", "title":"Open Settings",     "shortcut":"",    "sub":"System",    "category":"Command","icon":"[S]","type":"settings","command":"ms-settings:",         "keywords":["settings","system","control","panel"]},
            {"id":"cmd_files",    "title":"Search my files",   "shortcut":"",    "sub":"Files",     "category":"Command","icon":"[?]","type":"action", "command":"search_files",           "keywords":["search","find","files","documents"]},
            {"id":"cmd_sysinfo",  "title":"System Diagnostics","shortcut":"",    "sub":"Diagnostics","category":"Command","icon":"[!]","type":"action","command":"system_info",            "keywords":["system","diagnostics","cpu","ram","specs"]},
            {"id":"cmd_lock",     "title":"Lock Workstation",  "shortcut":"Alt L","sub":"Security", "category":"Command","icon":"[L]","type":"action", "command":"rundll32.exe user32.dll,LockWorkStation","keywords":["lock","screen","security"]},
            {"id":"cmd_display",  "title":"Display Settings",  "shortcut":"",    "sub":"System",    "category":"Command","icon":"[V]","type":"settings","command":"ms-settings:display",  "keywords":["display","screen","resolution","brightness"]},
            {"id":"cmd_sound",    "title":"Sound Settings",    "shortcut":"",    "sub":"System",    "category":"Command","icon":"[A]","type":"settings","command":"ms-settings:sound",    "keywords":["sound","volume","audio","speaker"]},
            {"id":"cmd_network",  "title":"Network Settings",  "shortcut":"",    "sub":"Network",   "category":"Command","icon":"[W]","type":"settings","command":"ms-settings:network",  "keywords":["network","wifi","internet","ethernet"]},
            {"id":"ai_sum",       "title":"Summarize my work today", "shortcut":"","sub":"Ask AI","category":"AI / Ask","icon":"(*)","type":"ai","command":"Summarize my work today",         "keywords":["summarize","work","today","summary"]},
            {"id":"ai_yst",       "title":"What was I working on?",  "shortcut":"","sub":"Ask AI","category":"AI / Ask","icon":"(*)","type":"ai","command":"What was I working on yesterday?","keywords":["yesterday","working","history","context"]},
            {"id":"ai_act",       "title":"Show my recent activity", "shortcut":"","sub":"Ask AI","category":"AI / Ask","icon":"(*)","type":"ai","command":"Show my recent activity",        "keywords":["activity","recent","history","tasks"]},
        ]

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
        self.move((screen.width()-w)//2, max(60, (screen.height()-h)//3))

    def _build_ui(self):
        outer = QVBoxLayout(self); outer.setContentsMargins(0,0,0,0)
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(55); shadow.setOffset(0,14); shadow.setColor(QColor(0,0,0,170))
        self.glass = GlassFrame(radius=CORNER, parent=self)
        self.glass.setFixedSize(COMPACT_W, COMPACT_H)
        self.glass.setGraphicsEffect(shadow)
        outer.addWidget(self.glass)
        gl = QVBoxLayout(self.glass); gl.setContentsMargins(0,0,0,0); gl.setSpacing(0)
        self.stack = QStackedWidget(self.glass)
        self.stack.setStyleSheet("background:transparent;border:none;")
        gl.addWidget(self.stack)

        # Page 0: Compact bar
        cp = QWidget(); cp.setStyleSheet("background:transparent;")
        cpl = QHBoxLayout(cp); cpl.setContentsMargins(16,0,16,0); cpl.setSpacing(12)
        omega = QLabel("O"); omega.setFont(QFont("Segoe UI",13,QFont.Weight.DemiBold))
        omega.setFixedSize(30,30); omega.setAlignment(Qt.AlignmentFlag.AlignCenter)
        omega.setStyleSheet("color:rgba(150,185,255,1);background:rgba(59,111,240,0.18);"
                            "border:1px solid rgba(59,111,240,0.35);border-radius:8px;")
        cpl.addWidget(omega)
        div = QFrame(); div.setFixedSize(1,28); div.setStyleSheet("background:rgba(255,255,255,0.12);")
        cpl.addWidget(div)
        self.search_field = QLineEdit()
        self.search_field.setPlaceholderText("Search for apps, files, commands, or ask anything...")
        self.search_field.setFont(QFont("Segoe UI",11))
        self.search_field.setStyleSheet("QLineEdit{color:rgba(215,225,255,1);background:transparent;border:none;"
                                        "selection-background-color:rgba(59,111,240,0.4);}"
                                        "QLineEdit::placeholder{color:rgba(90,105,140,1);}")
        self.search_field.textChanged.connect(self._on_search_changed)
        self.search_field.returnPressed.connect(self._on_enter_pressed)
        cpl.addWidget(self.search_field, stretch=1)
        ask_lbl = QLabel("Ask AI"); ask_lbl.setFont(QFont("Segoe UI",9))
        ask_lbl.setStyleSheet("color:rgba(110,126,165,1);background:transparent;")
        cpl.addWidget(ask_lbl)
        self.tab_pill = QLabel("Tab"); self.tab_pill.setFont(QFont("Segoe UI",8,QFont.Weight.DemiBold))
        self.tab_pill.setStyleSheet("color:rgba(125,140,175,1);background:rgba(255,255,255,0.08);"
                                    "border:1px solid rgba(255,255,255,0.14);border-radius:5px;padding:2px 7px;")
        cpl.addWidget(self.tab_pill)
        self.stack.addWidget(cp)

        # Page 1: Expanded
        ep = QWidget(); ep.setStyleSheet("background:transparent;")
        ep_lay = QVBoxLayout(ep); ep_lay.setContentsMargins(0,0,0,0); ep_lay.setSpacing(0)

        # Top bar
        tb = QFrame(); tb.setFixedHeight(58)
        tb.setStyleSheet("QFrame{background:rgba(18,24,42,0.95);"
                         "border-bottom:1px solid rgba(255,255,255,0.07);"
                         "border-top-left-radius:16px;border-top-right-radius:16px;}")
        tbl = QHBoxLayout(tb); tbl.setContentsMargins(16,0,16,0); tbl.setSpacing(12)
        bc = QVBoxLayout(); bc.setSpacing(0)
        ob = QLabel("O  Omega"); ob.setFont(QFont("Segoe UI",10,QFont.Weight.DemiBold))
        ob.setStyleSheet("color:rgba(175,195,255,1);background:transparent;"); bc.addWidget(ob)
        tg = QLabel("Your personal AI layer"); tg.setFont(QFont("Segoe UI",7))
        tg.setStyleSheet("color:rgba(72,88,125,1);background:transparent;"); bc.addWidget(tg)
        tbl.addLayout(bc)
        sw = QFrame()
        sw.setStyleSheet("QFrame{background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.10);border-radius:10px;}")
        swl = QHBoxLayout(sw); swl.setContentsMargins(12,0,12,0); swl.setSpacing(8)
        si = QLabel("[?]"); si.setFont(QFont("Segoe UI",9))
        si.setStyleSheet("background:transparent;color:rgba(90,108,148,1);"); swl.addWidget(si)
        self.exp_search = QLineEdit()
        self.exp_search.setPlaceholderText("Search for apps, files, commands, or ask anything...")
        self.exp_search.setFont(QFont("Segoe UI",10))
        self.exp_search.setStyleSheet("QLineEdit{color:rgba(215,225,255,1);background:transparent;border:none;"
                                      "selection-background-color:rgba(59,111,240,0.4);}"
                                      "QLineEdit::placeholder{color:rgba(72,88,125,1);}")
        self.exp_search.textChanged.connect(self._on_exp_search_changed)
        self.exp_search.returnPressed.connect(self._on_enter_pressed)
        swl.addWidget(self.exp_search, stretch=1); tbl.addWidget(sw, stretch=1)
        for txt in ("Ask AI","Tab"):
            l = QLabel(txt); l.setFont(QFont("Segoe UI",9))
            l.setStyleSheet("color:rgba(115,132,172,1);background:rgba(255,255,255,0.07);"
                            "border:1px solid rgba(255,255,255,0.12);border-radius:6px;padding:3px 9px;")
            tbl.addWidget(l)
        gear = QLabel("[*]"); gear.setFont(QFont("Segoe UI",11))
        gear.setStyleSheet("color:rgba(90,108,148,1);background:transparent;")
        gear.setCursor(Qt.CursorShape.PointingHandCursor); tbl.addWidget(gear)
        ep_lay.addWidget(tb)

        body = QHBoxLayout(); body.setContentsMargins(0,0,0,0); body.setSpacing(0)

        # Sidebar
        sbf = QFrame(); sbf.setFixedWidth(SIDEBAR_W)
        sbf.setStyleSheet("QFrame{background:rgba(12,16,28,0.86);"
                          "border-right:1px solid rgba(255,255,255,0.06);border-bottom-left-radius:16px;}")
        sbl = QVBoxLayout(sbf); sbl.setContentsMargins(8,10,8,10); sbl.setSpacing(2)
        self.sidebar_items = {}
        for cat_id, label, icon in CATEGORIES:
            si2 = SidebarItem(cat_id, label, icon, count=0)
            si2.clicked.connect(self._on_cat_selected)
            self.sidebar_items[cat_id] = si2; sbl.addWidget(si2)
        self.sidebar_items["all"].set_selected(True)
        sbl.addStretch()
        sr = QHBoxLayout()
        sd = QLabel("*"); sd.setFont(QFont("Segoe UI",8))
        sd.setStyleSheet("color:rgba(48,210,120,1);background:transparent;"); sr.addWidget(sd)
        sl2 = QLabel("Omega is ready"); sl2.setFont(QFont("Segoe UI",8))
        sl2.setStyleSheet("color:rgba(72,88,125,1);background:transparent;")
        sr.addWidget(sl2); sr.addStretch(); sbl.addLayout(sr)
        body.addWidget(sbf)

        # Center results
        cf = QFrame(); cf.setStyleSheet("background:transparent;border:none;")
        cfl = QVBoxLayout(cf); cfl.setContentsMargins(0,0,0,0); cfl.setSpacing(0)
        self.results_hdr = QLabel("Top Results")
        self.results_hdr.setFont(QFont("Segoe UI",8,QFont.Weight.DemiBold))
        self.results_hdr.setStyleSheet("color:rgba(80,95,132,1);background:transparent;padding:10px 14px 4px 14px;")
        cfl.addWidget(self.results_hdr)
        self.result_list = QListWidget()
        self.result_list.setStyleSheet(
            "QListWidget{background:transparent;border:none;outline:none;padding:2px 6px;}"
            "QScrollBar:vertical{background:transparent;width:5px;margin:4px 2px 4px 0;}"
            "QScrollBar::handle:vertical{background:rgba(255,255,255,0.12);border-radius:2px;min-height:20px;}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
        )
        self.result_list.setItemDelegate(ResultDelegate(self.result_list))
        self.result_list.setMouseTracking(True)
        self.result_list.itemClicked.connect(self._on_item_clicked)
        self.result_list.currentItemChanged.connect(self._on_selection_changed)
        cfl.addWidget(self.result_list, stretch=1)
        body.addWidget(cf, stretch=1)
        vsep = QFrame(); vsep.setFixedWidth(1)
        vsep.setStyleSheet("background:rgba(255,255,255,0.06);")
        body.addWidget(vsep)
        self.detail_panel = DetailPanel()
        self.detail_panel.setFixedWidth(DETAIL_W)
        self.detail_panel.setStyleSheet("background:rgba(10,14,24,0.82);border-bottom-right-radius:16px;")
        body.addWidget(self.detail_panel)
        ep_lay.addLayout(body, stretch=1)

        # Bottom bar
        bb = QFrame(); bb.setFixedHeight(34)
        bb.setStyleSheet("QFrame{background:rgba(10,14,24,0.96);"
                         "border-top:1px solid rgba(255,255,255,0.06);"
                         "border-bottom-left-radius:16px;border-bottom-right-radius:16px;}")
        bbl = QHBoxLayout(bb); bbl.setContentsMargins(16,0,16,0); bbl.setSpacing(0)
        bbl.addStretch()
        for txt, ico in [("Navigate","^v"),("Open","<<"),("Close","Esc")]:
            il = QLabel(ico); il.setFont(QFont("Segoe UI",8))
            il.setStyleSheet("color:rgba(125,140,178,1);background:rgba(255,255,255,0.07);"
                             "border:1px solid rgba(255,255,255,0.10);border-radius:4px;"
                             "padding:1px 5px;margin-right:3px;")
            bbl.addWidget(il)
            tl2 = QLabel(txt); tl2.setFont(QFont("Segoe UI",8))
            tl2.setStyleSheet("color:rgba(72,88,125,1);background:transparent;margin-right:14px;")
            bbl.addWidget(tl2)
        ep_lay.addWidget(bb)
        self.stack.addWidget(ep)

        # Page 2: AI stream
        ap = QWidget(); ap.setStyleSheet("background:transparent;")
        apl = QVBoxLayout(ap); apl.setContentsMargins(20,16,20,16); apl.setSpacing(10)
        self.ai_query_label = QLabel("")
        self.ai_query_label.setFont(QFont("Segoe UI",11,QFont.Weight.DemiBold))
        self.ai_query_label.setStyleSheet("color:rgba(195,210,255,1);background:transparent;")
        apl.addWidget(self.ai_query_label)
        self.ai_response_text = QTextEdit()
        self.ai_response_text.setReadOnly(True)
        self.ai_response_text.setFont(QFont("Segoe UI",10))
        self.ai_response_text.setStyleSheet(
            "QTextEdit{color:rgba(195,210,240,1);background:rgba(255,255,255,0.04);"
            "border:1px solid rgba(255,255,255,0.08);border-radius:10px;padding:12px;}"
            "QScrollBar:vertical{background:transparent;width:5px;}"
            "QScrollBar::handle:vertical{background:rgba(255,255,255,0.12);border-radius:2px;}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
        )
        apl.addWidget(self.ai_response_text, stretch=1)
        self.stack.addWidget(ap)
        self._populate_results("")

    def _setup_animations(self):
        self.fade_anim = QPropertyAnimation(self, b"windowOpacity")
        self.fade_anim.setDuration(140)
        self.fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _fetch_workspaces(self):
        try:
            res = requests.get(f"{self.api_url}/workspaces/",
                               headers={"X-API-Key": self.api_key}, timeout=2)
            if res.status_code == 200:
                data = res.json().get("workspaces") or []
                self.cached_workspaces = [
                    {"id":f"ws_{w.get('name')}",
                     "title":f"{str(w.get('name','')).capitalize()} Workspace",
                     "shortcut":"","sub":" . ".join(w.get("apps") or []) or "Workspace",
                     "category":"Workspace","icon":"[W]","type":"workspace",
                     "command":f"launch workspace {w.get('name')}",
                     "keywords":[w.get("name",""),"workspace"]+(w.get("apps") or [])}
                    for w in data
                ]
                self._populate_results(self.search_field.text())
        except Exception:
            pass

    def _score(self, item, q):
        t  = item["title"].lower()
        ks = [k.lower() for k in item.get("keywords",[])]
        if t == q:           return 100
        if t.startswith(q): return 60
        if q in t:          return 40
        for k in ks:
            if k == q:           return 55
            if k.startswith(q): return 35
            if q in k:          return 20
        return 0

    def _populate_results(self, query):
        q = query.strip().lower()
        all_items = self.registry + self.cached_workspaces
        if not q:
            self._all_results = all_items
        else:
            scored = [(self._score(i,q), i) for i in all_items if self._score(i,q) > 0]
            scored.sort(key=lambda x: x[0], reverse=True)
            self._all_results = [x[1] for x in scored]
        self._update_counts()
        self._render_results()

    def _update_counts(self):
        cmap = {"app":"app","settings":"settings","action":"settings",
                "workspace":"workspace","file":"file","folder":"folder","ai":"ai"}
        counts = {c:0 for c in CAT_ORDER}
        for item in self._all_results:
            k = cmap.get(item.get("type",""),"settings")
            counts[k] = counts.get(k,0) + 1
        for cat_id, si in self.sidebar_items.items():
            si.set_count(len(self._all_results) if cat_id=="all" else counts.get(cat_id,0))

    def _render_results(self):
        self.result_list.clear()
        q = (self.exp_search.text() if self._expanded else self.search_field.text()).strip().lower()
        active = self._active_cat
        filtered = self._all_results
        if active != "all":
            tmap = {"app":["app"],"settings":["settings","action"],"workspace":["workspace"],
                    "file":["file"],"folder":["folder"],"ai":["ai"]}
            allowed = tmap.get(active,[active])
            filtered = [i for i in filtered if i.get("type") in allowed]
        if q and not filtered:
            filtered = [{"id":"dyn_ai","title":f"Ask Omega: '{q}'","shortcut":"",
                         "sub":"Ask AI","category":"AI / Ask","icon":"(*)","type":"ai","command":q}]
        groups = {}
        gmap = {"app":"Applications","settings":"Commands","action":"Commands",
                "workspace":"Workspaces","file":"Files","folder":"Folders","ai":"Ask AI"}
        for item in filtered:
            grp = gmap.get(item.get("type",""),"Results")
            groups.setdefault(grp,[]).append(item)
        hdr = "Top Results" if not q else f'Results for "{q}"';  self.results_hdr.setText(hdr)
        GORD = ["Applications","Workspaces","Commands","Files","Folders","Ask AI","Results"]
        first = True
        for grp in GORD:
            items = groups.get(grp)
            if not items: continue
            h = QListWidgetItem()
            h.setData(Qt.ItemDataRole.UserRole, {"is_header":True,"title":grp.upper()})
            h.setFlags(Qt.ItemFlag.NoItemFlags); self.result_list.addItem(h)
            for item in items:
                li = QListWidgetItem()
                li.setData(Qt.ItemDataRole.UserRole, item)
                li.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsSelectable)
                self.result_list.addItem(li)
                if first:
                    self.result_list.setCurrentItem(li)
                    self.detail_panel.update_detail(item)
                    first = False
        if first: self.detail_panel.clear()

    def _on_search_changed(self, text):
        if text.strip():
            self._expand()
            self.exp_search.blockSignals(True); self.exp_search.setText(text); self.exp_search.blockSignals(False)
        self._populate_results(text)

    def _on_exp_search_changed(self, text):
        self.search_field.blockSignals(True); self.search_field.setText(text); self.search_field.blockSignals(False)
        self._populate_results(text)

    def _on_cat_selected(self, cat_id):
        for cid, si in self.sidebar_items.items(): si.set_selected(cid==cat_id)
        self._active_cat = cat_id; self._render_results()

    def _on_selection_changed(self, current, previous):
        if not current: return
        data = current.data(Qt.ItemDataRole.UserRole) or {}
        if not data.get("is_header"): self.detail_panel.update_detail(data)

    def _on_item_clicked(self, item):
        data = item.data(Qt.ItemDataRole.UserRole) or {}
        if not data.get("is_header"): self._execute_item(data)

    def _on_enter_pressed(self):
        if self.stack.currentIndex() == 2 and self.ai_mode:
            q = (self.exp_search.text() or self.search_field.text()).strip()
            if q: self._start_ai_stream(q)
            return
        cur = self.result_list.currentItem()
        if not cur:
            q = (self.exp_search.text() or self.search_field.text()).strip()
            if q: self._start_ai_stream(q)
            return
        data = cur.data(Qt.ItemDataRole.UserRole) or {}
        if not data.get("is_header"): self._execute_item(data)

    def _execute_item(self, data):
        itype = data.get("type",""); cmd = data.get("command","")
        logger.info(f"Executing: {data.get('title')} ({itype}: {cmd})")
        if itype == "app":
            try: subprocess.Popen(cmd, shell=True); self.animate_hide()
            except Exception as e: logger.error(f"App launch error: {e}")
        elif itype == "settings":
            try: os.startfile(cmd); self.animate_hide()
            except Exception as e: logger.error(f"Settings error: {e}")
        elif itype == "action":
            if cmd == "system_info": self._fetch_system_diagnostics()
            else:
                try: subprocess.Popen(cmd, shell=True); self.animate_hide()
                except Exception as e: logger.error(f"Action error: {e}")
        elif itype == "workspace":
            ws_name = data.get("title","").replace(" Workspace","").strip().lower()
            try: requests.post(f"{self.api_url}/workspaces/{ws_name}/launch",
                               headers={"X-API-Key": self.api_key}, timeout=3)
            except Exception: pass
            self.animate_hide()
        elif itype in ("file","folder"):
            try: os.startfile(cmd)
            except Exception as e: logger.error(f"File error: {e}")
            self.animate_hide()
        elif itype == "ai":
            self._start_ai_stream(cmd)

    def _fetch_system_diagnostics(self):
        self._start_ai_stream_view("System Diagnostics")
        try:
            res = requests.get(f"{self.api_url}/actions/system-info",
                               headers={"X-API-Key": self.api_key}, timeout=4)
            if res.status_code == 200:
                info = res.json()
                text = (f"CPU:  {info.get('cpu_percent',0)}%\n"
                        f"RAM:  {info.get('ram_used_gb',0)}/{info.get('ram_total_gb',0)} GB "
                        f"({info.get('ram_percent',0)}%)\nDisk: {info.get('disk_percent',0)}%\n\nTop Processes:\n")
                for p in info.get("top_processes",[]):
                    text += f"  {p.get('name')}: CPU {p.get('cpu',0)}%  RAM {p.get('mem',0)}%\n"
                self.ai_response_text.setPlainText(text)
        except Exception:
            self.ai_response_text.setPlainText("Could not reach the Omega API. Is run_api.py running?")

    def _start_ai_stream_view(self, label):
        self._expand(); self.stack.setCurrentIndex(2)
        self.ai_mode = True
        self.ai_query_label.setText(f"(*) {label}")
        self.ai_response_text.clear()

    def _start_ai_stream(self, query):
        self._start_ai_stream_view(query)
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

    def _on_stream_done(self): pass
    def _on_stream_error(self, err): self.ai_response_text.setPlainText(f"Error: {err}")

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            if self.stack.currentIndex() == 2:
                self.stack.setCurrentIndex(1 if self._expanded else 0); self.ai_mode = False
            elif self._expanded and not self.search_field.text():
                self._collapse()
            elif self.search_field.text():
                self.search_field.clear(); self.exp_search.clear()
            else:
                self.animate_hide()
        elif key == Qt.Key.Key_Tab:
            q = (self.exp_search.text() if self._expanded else self.search_field.text()).strip()
            if q: self._start_ai_stream(q)
            else: self._start_ai_stream_view("Ask Omega AI anything...")
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            if self._expanded and self.stack.currentIndex() == 1:
                self._nav(+1 if key==Qt.Key.Key_Down else -1)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._on_enter_pressed()
        else:
            super().keyPressEvent(event)

    def _nav(self, d):
        cur = self.result_list.currentRow(); count = self.result_list.count(); row = cur+d
        while 0 <= row < count:
            data = self.result_list.item(row).data(Qt.ItemDataRole.UserRole) or {}
            if not data.get("is_header"): self.result_list.setCurrentRow(row); break
            row += d

    def _expand(self):
        if self._expanded: return
        self._expanded = True
        self._center(EXPANDED_W, EXPANDED_H)
        self.setFixedSize(EXPANDED_W, EXPANDED_H)
        self.glass.setFixedSize(EXPANDED_W, EXPANDED_H)
        self.stack.setCurrentIndex(1); self.exp_search.setFocus()

    def _collapse(self):
        if not self._expanded: return
        self._expanded = False
        self._populate_results("")
        self._center(COMPACT_W, COMPACT_H)
        self.setFixedSize(COMPACT_W, COMPACT_H)
        self.glass.setFixedSize(COMPACT_W, COMPACT_H)
        self.stack.setCurrentIndex(0)
        self.search_field.clear(); self.exp_search.clear(); self.search_field.setFocus()

    def animate_show(self):
        self._hiding = False; self.fade_anim.stop()
        self._expanded = False; self._active_cat = "all"
        for cid, si in self.sidebar_items.items(): si.set_selected(cid=="all")
        self.search_field.clear(); self.exp_search.clear()
        self.ai_mode = False; self.stack.setCurrentIndex(0); self._populate_results("")
        self._center(COMPACT_W, COMPACT_H)
        self.setFixedSize(COMPACT_W, COMPACT_H); self.glass.setFixedSize(COMPACT_W, COMPACT_H)
        self.setWindowOpacity(0.0); self.show(); self.activateWindow(); self.search_field.setFocus()
        self.fade_anim.setStartValue(0.0); self.fade_anim.setEndValue(1.0); self.fade_anim.start()

    def animate_hide(self):
        self._hiding = True; self.fade_anim.stop()
        try: self.fade_anim.finished.disconnect(self._do_hide)
        except Exception: pass
        self.fade_anim.finished.connect(self._do_hide)
        self.fade_anim.setStartValue(self.windowOpacity()); self.fade_anim.setEndValue(0.0)
        self.fade_anim.start()

    def _do_hide(self):
        try: self.fade_anim.finished.disconnect(self._do_hide)
        except Exception: pass
        self._hiding = False; self.hide(); self.setWindowOpacity(1.0)

    def toggle(self):
        if getattr(self, "_hiding", False):
            self.fade_anim.stop(); self._do_hide(); self.animate_show()
        elif self.isVisible():
            self.animate_hide()
        else:
            self.animate_show()


def start_overlay():
    """Start the Omega desktop overlay."""
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    overlay = JarvisOverlay()
    try:
        import keyboard
        keyboard.add_hotkey("ctrl+space", lambda: QTimer.singleShot(0, overlay.toggle), suppress=True)
        logger.info("Global hotkey registered: Ctrl+Space")
    except Exception as e:
        logger.warning(f"Global hotkey note: {e}")
    overlay.animate_show()
    print("[Overlay] Omega overlay started. Press Ctrl+Space to toggle.")
    sys.exit(app.exec())


if __name__ == "__main__":
    start_overlay()
