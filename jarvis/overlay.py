"""
Hotkey Overlay for Jarvis Core.

A premium PyQt6 overlay that appears when the user presses Ctrl+Space
anywhere on Windows. Features a dark, glassmorphic command palette
with streaming LLM responses via the localhost FastAPI server.
"""

import sys
import json
import threading
import requests
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QTextEdit, QPushButton, QGraphicsOpacityEffect,
    QScrollArea, QFrame,
)
from PyQt6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve,
    pyqtSignal, QThread, QSize, QPoint,
)
from PyQt6.QtGui import (
    QFont, QColor, QPainter, QBrush, QPen, QFontDatabase,
    QKeySequence, QShortcut, QPalette, QLinearGradient,
    QPainterPath, QRegion, QCursor,
)
from jarvis.config import get
from jarvis.logger import setup_logger

logger = setup_logger("jarvis.overlay")

# ─── Design Constants ─────────────────────────────────────────────

BG_PRIMARY = "#0D0D0D"
BG_SECONDARY = "#161616"
BG_INPUT = "#1A1A1A"
BG_HOVER = "#222222"
ACCENT = "#6C63FF"
ACCENT_DIM = "#4A42CC"
TEXT_PRIMARY = "#FFFFFF"
TEXT_SECONDARY = "#888888"
TEXT_MUTED = "#555555"
BORDER = "#2A2A2A"
STATUS_ONLINE = "#4ADE80"
STATUS_THINKING = "#FBBF24"
OVERLAY_WIDTH = 640
OVERLAY_HEIGHT = 480
CORNER_RADIUS = 16


# ─── Streaming Worker Thread ─────────────────────────────────────

class StreamWorker(QThread):
    """Background thread that streams responses from the FastAPI server."""
    token_received = pyqtSignal(str)
    stream_finished = pyqtSignal()
    stream_error = pyqtSignal(str)

    def __init__(self, message, api_url, api_key):
        super().__init__()
        self.message = message
        self.api_url = api_url
        self.api_key = api_key

    def run(self):
        """Stream response from the API via SSE."""
        try:
            response = requests.post(
                f"{self.api_url}/chat/stream",
                json={"message": self.message, "use_context": True},
                headers={"X-API-Key": self.api_key},
                stream=True,
                timeout=60,
            )

            if response.status_code != 200:
                self.stream_error.emit(f"API error: {response.status_code}")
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
            self.stream_error.emit(
                "Cannot connect to Jarvis API. Is run_api.py running?"
            )
        except Exception as e:
            self.stream_error.emit(str(e))


# ─── Main Overlay Widget ─────────────────────────────────────────

class JarvisOverlay(QWidget):
    """
    The main overlay window — a premium command palette for Jarvis.

    Appears centered on screen with a dark glassmorphic design.
    Frameless, always on top, with fade + scale animations.
    """

    def __init__(self):
        super().__init__()
        self.api_url = "http://127.0.0.1:8000"
        self.api_key = get("api_key", "jarvis-dev-key-change-in-production")
        self.recent_queries = []
        self.stream_worker = None
        self.is_thinking = False

        self._setup_window()
        self._setup_ui()
        self._setup_animations()

    def _setup_window(self):
        """Configure the frameless, always-on-top window."""
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(OVERLAY_WIDTH, OVERLAY_HEIGHT)

        # Center on screen
        screen = QApplication.primaryScreen().geometry()
        x = (screen.width() - OVERLAY_WIDTH) // 2
        y = (screen.height() - OVERLAY_HEIGHT) // 3  # Slightly above center
        self.move(x, y)

    def _setup_ui(self):
        """Build the overlay UI layout."""
        # Main container with rounded corners
        self.container = QFrame(self)
        self.container.setFixedSize(OVERLAY_WIDTH, OVERLAY_HEIGHT)
        self.container.setStyleSheet(f"""
            QFrame {{
                background-color: {BG_PRIMARY};
                border-radius: {CORNER_RADIUS}px;
                border: 1px solid {BORDER};
            }}
        """)

        layout = QVBoxLayout(self.container)
        layout.setContentsMargins(20, 16, 20, 12)
        layout.setSpacing(12)

        # ─── Top Bar ─────────────────────────────────────────
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)

        # Jarvis label
        jarvis_label = QLabel("JARVIS")
        jarvis_label.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        jarvis_label.setStyleSheet(f"""
            color: {ACCENT};
            letter-spacing: 3px;
            padding: 0;
        """)
        top_bar.addWidget(jarvis_label)

        top_bar.addStretch()

        # Status dot
        self.status_dot = QLabel("●")
        self.status_dot.setFont(QFont("Segoe UI", 8))
        self.status_dot.setStyleSheet(f"color: {STATUS_ONLINE}; padding: 0;")
        top_bar.addWidget(self.status_dot)

        # Close button
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(24, 24)
        close_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        close_btn.setStyleSheet(f"""
            QPushButton {{
                color: {TEXT_MUTED};
                background: transparent;
                border: none;
                font-size: 14px;
                border-radius: 12px;
            }}
            QPushButton:hover {{
                color: {TEXT_PRIMARY};
                background: {BG_HOVER};
            }}
        """)
        close_btn.clicked.connect(self.animate_hide)
        top_bar.addWidget(close_btn)

        layout.addLayout(top_bar)

        # ─── Input Area ──────────────────────────────────────
        input_container = QHBoxLayout()
        input_container.setSpacing(12)

        # J badge
        badge = QLabel("J")
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        badge.setStyleSheet(f"""
            QLabel {{
                color: {TEXT_PRIMARY};
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 {ACCENT}, stop:1 {ACCENT_DIM}
                );
                border-radius: 10px;
            }}
        """)
        input_container.addWidget(badge)

        # Text input
        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("Ask Jarvis anything...")
        self.input_field.setFont(QFont("Segoe UI", 14))
        self.input_field.setFixedHeight(48)
        self.input_field.setStyleSheet(f"""
            QLineEdit {{
                color: {TEXT_PRIMARY};
                background-color: {BG_INPUT};
                border: 1px solid {BORDER};
                border-radius: 10px;
                padding: 0 16px;
                selection-background-color: {ACCENT};
            }}
            QLineEdit:focus {{
                border-color: {ACCENT};
            }}
            QLineEdit::placeholder {{
                color: {TEXT_MUTED};
            }}
        """)
        self.input_field.returnPressed.connect(self._on_submit)
        input_container.addWidget(self.input_field)

        layout.addLayout(input_container)

        # ─── Response Area ───────────────────────────────────
        self.response_area = QTextEdit()
        self.response_area.setReadOnly(True)
        self.response_area.setFont(QFont("Segoe UI", 11))
        self.response_area.setStyleSheet(f"""
            QTextEdit {{
                color: {TEXT_SECONDARY};
                background-color: {BG_SECONDARY};
                border: 1px solid {BORDER};
                border-radius: 10px;
                padding: 12px;
                selection-background-color: {ACCENT};
            }}
            QScrollBar:vertical {{
                background: {BG_SECONDARY};
                width: 6px;
                border-radius: 3px;
            }}
            QScrollBar::handle:vertical {{
                background: {TEXT_MUTED};
                border-radius: 3px;
                min-height: 20px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0;
            }}
        """)
        self.response_area.setPlaceholderText(
            "Responses will appear here..."
        )
        layout.addWidget(self.response_area, stretch=1)

        # ─── Recent Queries ──────────────────────────────────
        self.recent_label = QLabel("")
        self.recent_label.setFont(QFont("Segoe UI", 9))
        self.recent_label.setStyleSheet(f"color: {TEXT_MUTED}; padding: 4px 0;")
        self.recent_label.setWordWrap(True)
        layout.addWidget(self.recent_label)

        # ─── Footer ──────────────────────────────────────────
        footer = QLabel("↵ send    esc dismiss    ctrl+space toggle")
        footer.setFont(QFont("Segoe UI", 8))
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        footer.setStyleSheet(f"""
            color: {TEXT_MUTED};
            padding: 4px 0 0 0;
            letter-spacing: 1px;
        """)
        layout.addWidget(footer)

    def _setup_animations(self):
        """Set up fade and scale animations."""
        self.opacity_effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.opacity_effect)
        self.opacity_effect.setOpacity(0.0)

        self.fade_anim = QPropertyAnimation(self.opacity_effect, b"opacity")
        self.fade_anim.setDuration(150)
        self.fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _update_recent_display(self):
        """Show recent queries when input is empty."""
        if self.recent_queries:
            recent_text = "Recent: " + "  •  ".join(
                self.recent_queries[-5:]
            )
            self.recent_label.setText(recent_text)
        else:
            self.recent_label.setText("")

    def _set_status(self, thinking=False):
        """Update the status indicator dot."""
        self.is_thinking = thinking
        if thinking:
            self.status_dot.setStyleSheet(f"color: {STATUS_THINKING}; padding: 0;")
        else:
            self.status_dot.setStyleSheet(f"color: {STATUS_ONLINE}; padding: 0;")

    # ─── Event Handlers ──────────────────────────────────────────

    def _on_submit(self):
        """Handle Enter key — send message to API."""
        message = self.input_field.text().strip()
        if not message:
            return

        # Track query
        self.recent_queries.append(message)
        if len(self.recent_queries) > 10:
            self.recent_queries = self.recent_queries[-10:]

        # Clear and show thinking state
        self.input_field.clear()
        self.response_area.clear()
        self.response_area.setStyleSheet(
            self.response_area.styleSheet().replace(
                f"color: {TEXT_SECONDARY}", f"color: {TEXT_PRIMARY}"
            )
        )
        self._set_status(thinking=True)

        # Start streaming in background thread
        self.stream_worker = StreamWorker(message, self.api_url, self.api_key)
        self.stream_worker.token_received.connect(self._on_token)
        self.stream_worker.stream_finished.connect(self._on_stream_done)
        self.stream_worker.stream_error.connect(self._on_stream_error)
        self.stream_worker.start()

    def _on_token(self, token):
        """Handle a single streamed token."""
        cursor = self.response_area.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(token)
        self.response_area.setTextCursor(cursor)
        self.response_area.ensureCursorVisible()

    def _on_stream_done(self):
        """Handle stream completion."""
        self._set_status(thinking=False)
        self._update_recent_display()

    def _on_stream_error(self, error):
        """Handle stream error."""
        self._set_status(thinking=False)
        self.response_area.setPlainText(f"⚠ {error}")
        self.response_area.setStyleSheet(
            self.response_area.styleSheet().replace(
                f"color: {TEXT_PRIMARY}", f"color: #EF4444"
            )
        )

    def keyPressEvent(self, event):
        """Handle keyboard shortcuts."""
        if event.key() == Qt.Key.Key_Escape:
            self.animate_hide()
        else:
            super().keyPressEvent(event)

    # ─── Show / Hide Animations ──────────────────────────────────

    def animate_show(self):
        """Show overlay with fade-in animation."""
        # Re-center on primary screen
        screen = QApplication.primaryScreen().geometry()
        x = (screen.width() - OVERLAY_WIDTH) // 2
        y = (screen.height() - OVERLAY_HEIGHT) // 3
        self.move(x, y)

        self.show()
        self.activateWindow()
        self.input_field.setFocus()
        self._update_recent_display()

        self.fade_anim.setStartValue(0.0)
        self.fade_anim.setEndValue(1.0)
        self.fade_anim.setDuration(150)
        self.fade_anim.start()

    def animate_hide(self):
        """Hide overlay with fade-out animation."""
        self.fade_anim.setStartValue(1.0)
        self.fade_anim.setEndValue(0.0)
        self.fade_anim.setDuration(100)
        self.fade_anim.finished.connect(self._do_hide)
        self.fade_anim.start()

    def _do_hide(self):
        """Actually hide the window after animation completes."""
        self.hide()
        # Disconnect to avoid repeated connections
        try:
            self.fade_anim.finished.disconnect(self._do_hide)
        except TypeError:
            pass

    def toggle(self):
        """Toggle overlay visibility."""
        if self.isVisible():
            self.animate_hide()
        else:
            self.animate_show()


# ─── Global Hotkey Registration ───────────────────────────────────

def start_overlay():
    """
    Start the Jarvis overlay application.

    Registers Ctrl+Space as a global hotkey and runs the Qt event loop.
    """
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # Dark palette for the whole app
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG_PRIMARY))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Base, QColor(BG_SECONDARY))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT_PRIMARY))
    app.setPalette(palette)

    overlay = JarvisOverlay()

    # Register global hotkey (Ctrl+Space)
    try:
        import keyboard

        def on_hotkey():
            # Must use QTimer to interact with Qt from another thread
            QTimer.singleShot(0, overlay.toggle)

        keyboard.add_hotkey("ctrl+space", on_hotkey, suppress=True)
        logger.info("Global hotkey registered: Ctrl+Space")
    except ImportError:
        logger.warning(
            "keyboard library not available. "
            "Global hotkey disabled. Use run_overlay.py to launch."
        )
    except Exception as e:
        logger.warning(f"Failed to register global hotkey: {e}")

    # Show on startup
    overlay.animate_show()
    print("[Overlay] Jarvis overlay started. Press Ctrl+Space to toggle.")

    sys.exit(app.exec())


if __name__ == "__main__":
    start_overlay()
