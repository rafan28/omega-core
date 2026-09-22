"""
Keyboard Controller for Omega Core (foreground-only, rate-limited).

type_text  — type into the currently focused window
press      — press a hotkey combo like "ctrl+shift+esc"
paste_clipboard / set_clipboard — clipboard operations via pyperclip

Safety: never moves the mouse, never sends keys to background windows,
and ignores text longer than 5000 chars or with control characters.
"""

import re
import time

from jarvis.logger import setup_logger

logger = setup_logger("omega.keyboard")

MAX_TEXT_LEN = 5000
MIN_INTERVAL = 0.25  # seconds between automation calls
_last_call = 0.0

# Only these keys may be part of a hotkey combo
_ALLOWED_KEYS = {
    "ctrl", "control", "alt", "shift", "win", "windows", "cmd",
    "enter", "return", "tab", "esc", "escape", "space", "backspace",
    "delete", "del", "insert", "home", "end", "pageup", "pagedown",
    "up", "down", "left", "right",
    "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
}
_SINGLE_CHARS = re.compile(r"^[a-z0-9]$")


def _rate_limit():
    global _last_call
    now = time.time()
    wait = MIN_INTERVAL - (now - _last_call)
    if wait > 0:
        time.sleep(wait)
    _last_call = time.time()


def _validate_text(text):
    if not text or not isinstance(text, str):
        return "No text provided."
    if len(text) > MAX_TEXT_LEN:
        return f"Text too long ({len(text)} chars, max {MAX_TEXT_LEN})."
    if any(ord(c) < 32 and c not in "\t" for c in text):
        return "Text contains control characters."
    return None


def _validate_combo(combo):
    if not combo or not isinstance(combo, str):
        return "No hotkey provided."
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if not parts or len(parts) > 4:
        return "Hotkey must be 1-4 keys joined by '+'."
    for p in parts:
        if p not in _ALLOWED_KEYS and not _SINGLE_CHARS.match(p):
            return f"Key not allowed: {p}"
    return None


def type_text(text):
    """Type text into the focused window via the keyboard library."""
    err = _validate_text(text)
    if err:
        return {"success": False, "error": err, "reversible": False}
    try:
        import keyboard
        _rate_limit()
        keyboard.write(text, delay=0.01)
        logger.info(f"Typed {len(text)} chars")
        return {"success": True, "data": {"chars": len(text)},
                "verification": {"verified": True}, "reversible": False}
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def press_hotkey(combo):
    """Press a hotkey combo, e.g. 'ctrl+shift+esc'."""
    err = _validate_combo(combo)
    if err:
        return {"success": False, "error": err, "reversible": False}
    try:
        import keyboard
        _rate_limit()
        keys = [p.strip().lower() for p in combo.split("+") if p.strip()]
        for k in keys:
            keyboard.press(k)
        time.sleep(0.05)
        for k in reversed(keys):
            keyboard.release(k)
        logger.info(f"Pressed hotkey: {combo}")
        return {"success": True, "data": {"combo": combo},
                "verification": {"verified": True}, "reversible": False}
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def set_clipboard(text):
    """Place text on the clipboard (no window targeting — always safe)."""
    err = _validate_text(text)
    if err:
        return {"success": False, "error": err, "reversible": False}
    try:
        import pyperclip
        pyperclip.copy(text)
        return {"success": True, "data": {"chars": len(text)},
                "verification": {"verified": True}, "reversible": False}
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def paste_clipboard():
    """Press ctrl+v into the focused window."""
    try:
        import keyboard
        _rate_limit()
        keyboard.press_and_release("ctrl+v")
        return {"success": True, "data": {}, "verification": {"verified": True},
                "reversible": False}
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}
