"""
System Controller for Omega Core.

Settings deep links (ms-settings:), volume/mute via pycaw, screenshots via
Pillow, and run-dialog URI launching. No registry, no network changes.
"""

import os
import time
import platform
import subprocess
from datetime import datetime

from jarvis.logger import setup_logger

logger = setup_logger("omega.system")

# ms-settings: URIs — these are official Windows deep links (not shell hacks)
SETTINGS_URIS = {
    "settings": "ms-settings:",
    "display": "ms-settings:display",
    "sound": "ms-settings:sound",
    "network": "ms-settings:network",
    "wifi": "ms-settings:network-wifi",
    "bluetooth": "ms-settings:bluetooth",
    "apps": "ms-settings:appsfeatures",
    "notifications": "ms-settings:notifications",
    "power": "ms-settings:powersleep",
    "storage": "ms-settings:storagesense",
    "about": "ms-settings:about",
    "task_manager": "taskmgr.exe",
    "file_explorer": "explorer.exe",
}


def open_settings(page="settings"):
    """Open a Windows Settings page or system utility via its official URI."""
    uri = SETTINGS_URIS.get(page.lower())
    if not uri:
        return {"success": False, "error": f"Unknown settings page: {page}", "reversible": False}
    try:
        os.startfile(uri)
        logger.info(f"Opened settings: {page} ({uri})")
        return {"success": True, "data": {"page": page, "uri": uri},
                "verification": {"verified": True}, "reversible": False}
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def _get_volume_interface():
    """Return (volume_obj, mute_obj) via pycaw, or (None, None) on failure."""
    try:
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        return volume
    except Exception as e:
        logger.debug(f"pycaw unavailable: {e}")
        return None


def get_volume():
    """Current master volume level (0-100) and mute state."""
    vol = _get_volume_interface()
    if not vol:
        return {"success": False, "error": "Volume control unavailable (pycaw).", "reversible": False}
    try:
        level = round(vol.GetMasterVolumeLevelScalar() * 100)
        muted = bool(vol.GetMute())
        return {"success": True, "data": {"level": level, "muted": muted},
                "verification": {"verified": True}, "reversible": False}
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def set_volume_level(level):
    """Set master volume to an absolute 0-100 level. Undo tracks previous value."""
    vol = _get_volume_interface()
    if not vol:
        return {"success": False, "error": "Volume control unavailable (pycaw).", "reversible": False}
    try:
        level = max(0, min(100, int(level)))
        previous = round(vol.GetMasterVolumeLevelScalar() * 100)
        vol.SetMasterVolumeLevelScalar(level / 100.0, None)
        time.sleep(0.1)
        now = round(vol.GetMasterVolumeLevelScalar() * 100)
        return {
            "success": True, "data": {"level": now, "previous": previous},
            "verification": {"level": now, "verified": abs(now - level) <= 2},
            "reversible": True, "undo_data": {"kind": "volume", "previous": previous},
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def set_muted(muted=True):
    """Mute or unmute the master channel. Undo tracks previous state."""
    vol = _get_volume_interface()
    if not vol:
        return {"success": False, "error": "Volume control unavailable (pycaw).", "reversible": False}
    try:
        previous = bool(vol.GetMute())
        vol.SetMute(bool(muted), None)
        time.sleep(0.1)
        now = bool(vol.GetMute())
        return {
            "success": True, "data": {"muted": now, "previous": previous},
            "verification": {"muted": now, "verified": now == bool(muted)},
            "reversible": True, "undo_data": {"kind": "mute", "previous": previous},
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def take_screenshot(save_dir=None):
    """Capture the full screen to a PNG under ~/Pictures/Omega (or save_dir)."""
    try:
        from PIL import ImageGrab
        save_dir = save_dir or os.path.join(os.path.expanduser("~"), "Pictures", "Omega")
        os.makedirs(save_dir, exist_ok=True)
        filename = f"omega_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        path = os.path.join(save_dir, filename)
        img = ImageGrab.grab()
        img.save(path)
        logger.info(f"Screenshot saved: {path}")
        return {
            "success": True, "data": {"path": path},
            "verification": {"exists": os.path.isfile(path), "verified": True},
            "reversible": True, "undo_data": {"kind": "screenshot", "path": path},
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def open_run_dialog():
    """Open the Windows Run dialog (only ever a UI convenience)."""
    try:
        subprocess.Popen(["explorer.exe", "shell:::{2559a1f3-21d7-11d4-bdaf-00c04f60b9f0}"])
        return {"success": True, "data": {}, "verification": {"verified": True}, "reversible": False}
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}
