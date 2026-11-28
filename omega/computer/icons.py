# -*- coding: utf-8 -*-
"""
Omega Computer - Windows Application & File Icon Extractor and Cache.

Extracts native Windows application icons (32x32 RGBA) directly from:
  - Windows shortcuts (.lnk), inspecting both explicit IconLocation and TargetPath
  - Standalone .ico files (including Valorant / Riot metadata icons)
  - Windows PE executables (.exe, .dll) at specific icon indices
  - UWP / Windows Store packaged applications (shell:AppsFolder\\<AppID>)
  - System tools and path-resolved binaries

Maintains a fast two-tier cache (In-memory dict + Persistent disk cache in logs/icon_cache)
to guarantee <0.01ms latency during user typing and autocomplete interactions.
"""

import os
import sys
import io
import time
import base64
import hashlib
import logging
import threading
import shutil
from typing import Optional, List, Dict, Tuple

logger = logging.getLogger("omega.computer.icons")

# Paths and cache setup
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_DISK_CACHE_DIR = os.path.join(_PROJECT_ROOT, "logs", "icon_cache")
os.makedirs(_DISK_CACHE_DIR, exist_ok=True)

# In-memory dictionary cache: normalized_key -> data:image/png;base64,...
_MEM_CACHE: Dict[str, str] = {}
_MEM_CACHE_LOCK = threading.Lock()

# Windows API definitions
_IS_WINDOWS = sys.platform == "win32"

if _IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    try:
        from comtypes import GUID, IUnknown, COMMETHOD, HRESULT
    except ImportError:
        GUID = None

    class SIZE(ctypes.Structure):
        _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class SHFILEINFOW(ctypes.Structure):
        _fields_ = [
            ("hIcon", wintypes.HICON),
            ("iIcon", ctypes.c_int),
            ("dwAttributes", wintypes.DWORD),
            ("szDisplayName", wintypes.WCHAR * 260),
            ("szTypeName", wintypes.WCHAR * 80),
        ]

    class ICONINFO(ctypes.Structure):
        _fields_ = [
            ("fIcon", wintypes.BOOL),
            ("xHotspot", wintypes.DWORD),
            ("yHotspot", wintypes.DWORD),
            ("hbmMask", wintypes.HANDLE),
            ("hbmColor", wintypes.HANDLE),
        ]

    # Explicit 64-bit safe Win32 API function signatures
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    user32.GetIconInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(ICONINFO)]
    user32.GetIconInfo.restype = wintypes.BOOL

    user32.DestroyIcon.argtypes = [wintypes.HANDLE]
    user32.DestroyIcon.restype = wintypes.BOOL

    user32.GetDC.argtypes = [wintypes.HANDLE]
    user32.GetDC.restype = wintypes.HANDLE

    user32.ReleaseDC.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    user32.ReleaseDC.restype = ctypes.c_int

    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi32.DeleteObject.restype = wintypes.BOOL

    gdi32.GetDIBits.argtypes = [
        wintypes.HANDLE,
        wintypes.HANDLE,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int

    if GUID is not None:
        class IShellItemImageFactory(IUnknown):
            _iid_ = GUID("{bcc18b79-ba16-442f-80c4-8a59c30c463b}")
            _methods_ = [
                COMMETHOD(
                    [],
                    HRESULT,
                    "GetImage",
                    (["in"], SIZE, "size"),
                    (["in"], wintypes.DWORD, "flags"),
                    (["out"], ctypes.POINTER(wintypes.HANDLE), "phbm"),
                )
            ]

        SHCreateItemFromParsingName = ctypes.windll.shell32.SHCreateItemFromParsingName
        SHCreateItemFromParsingName.argtypes = [
            wintypes.LPCWSTR,
            ctypes.c_void_p,
            ctypes.POINTER(GUID),
            ctypes.POINTER(ctypes.POINTER(IShellItemImageFactory)),
        ]
        SHCreateItemFromParsingName.restype = HRESULT
    else:
        IShellItemImageFactory = None


def parse_icon_location(loc_str: str) -> Tuple[Optional[str], int]:
    """
    Parse a Windows IconLocation string (e.g. 'C:/path/app.ico,0' or ',0')
    into (clean_file_path, icon_index).
    """
    if not loc_str:
        return None, 0
    s = str(loc_str).strip().strip('"\'')
    if "," in s:
        parts = s.rsplit(",", 1)
        path = parts[0].strip()
        try:
            idx = int(parts[1].strip())
        except ValueError:
            idx = 0
        return (path if path else None), idx
    return (s if s else None), 0


def _hbitmap_to_png_bytes(hbm, size: int = 32) -> Optional[bytes]:
    """Convert a Win32 HBITMAP handle into PNG bytes with alpha transparency."""
    if not _IS_WINDOWS or not hbm:
        return None
    try:
        from PIL import Image

        hdc = ctypes.windll.user32.GetDC(0)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = size
        bmi.biHeight = -size  # Top-down bitmap
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0  # BI_RGB

        buf = (ctypes.c_ubyte * (size * size * 4))()
        res = ctypes.windll.gdi32.GetDIBits(
            hdc, hbm, 0, size, ctypes.byref(buf), ctypes.byref(bmi), 0
        )
        ctypes.windll.user32.ReleaseDC(0, hdc)
        if not res:
            return None

        raw = bytearray(buf)
        # Convert BGRA to RGBA
        for i in range(0, len(raw), 4):
            b, g, r, a = raw[i : i + 4]
            raw[i] = r
            raw[i + 2] = b

        has_alpha = any(raw[i + 3] > 0 for i in range(0, len(raw), 4))
        if not has_alpha:
            for i in range(0, len(raw), 4):
                raw[i + 3] = 255

        img = Image.frombytes("RGBA", (size, size), bytes(raw))
        out = io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()
    except Exception as e:
        logger.debug(f"Failed converting HBITMAP to PNG: {e}")
        return None


def _hicon_to_png_bytes(hicon, size: int = 32) -> Optional[bytes]:
    """Convert a Win32 HICON handle into PNG bytes with alpha transparency."""
    if not _IS_WINDOWS or not hicon:
        return None
    try:
        from PIL import Image

        info = ICONINFO()
        ctypes.windll.user32.GetIconInfo(hicon, ctypes.byref(info))
        hdc = ctypes.windll.user32.GetDC(0)

        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = size
        bmi.biHeight = -size
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        buf = (ctypes.c_ubyte * (size * size * 4))()
        hbm = info.hbmColor if info.hbmColor else info.hbmMask
        ctypes.windll.gdi32.GetDIBits(
            hdc, hbm, 0, size, ctypes.byref(buf), ctypes.byref(bmi), 0
        )
        raw = bytearray(buf)
        for i in range(0, len(raw), 4):
            b, g, r, a = raw[i : i + 4]
            raw[i] = r
            raw[i + 2] = b

        has_alpha = any(raw[i + 3] > 0 for i in range(0, len(raw), 4))
        if not has_alpha and info.hbmMask:
            mask_buf = (ctypes.c_ubyte * (size * size * 4))()
            ctypes.windll.gdi32.GetDIBits(
                hdc, info.hbmMask, 0, size, ctypes.byref(mask_buf), ctypes.byref(bmi), 0
            )
            for i in range(0, len(raw), 4):
                raw[i + 3] = 0 if mask_buf[i] > 0 else 255
        elif not has_alpha:
            for i in range(0, len(raw), 4):
                raw[i + 3] = 255

        img = Image.frombytes("RGBA", (size, size), bytes(raw))
        if info.hbmColor:
            ctypes.windll.gdi32.DeleteObject(info.hbmColor)
        if info.hbmMask:
            ctypes.windll.gdi32.DeleteObject(info.hbmMask)
        ctypes.windll.user32.ReleaseDC(0, hdc)
        ctypes.windll.user32.DestroyIcon(hicon)

        out = io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()
    except Exception as e:
        logger.debug(f"Failed converting HICON to PNG: {e}")
        return None


def extract_ico_file(ico_path: str, size: int = 32) -> Optional[bytes]:
    """Directly load and extract an .ico file using PIL to preserve full color and alpha."""
    if not ico_path:
        return None
    expanded = os.path.expandvars(ico_path)
    if not os.path.exists(expanded):
        return None
    try:
        from PIL import Image

        img = Image.open(expanded)
        img = img.convert("RGBA")
        if img.size != (size, size):
            img = img.resize((size, size), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()
    except Exception as e:
        logger.debug(f"Failed loading .ico {ico_path}: {e}")
        return None


def extract_pe_icon(exe_or_dll_path: str, icon_idx: int = 0, size: int = 32) -> Optional[bytes]:
    """Extract embedded PE icon from an executable or DLL."""
    if not _IS_WINDOWS or not exe_or_dll_path:
        return None
    expanded = os.path.expandvars(exe_or_dll_path)
    if not os.path.exists(expanded):
        return None

    # Method 1: PrivateExtractIconsW
    try:
        hicons = (wintypes.HICON * 1)()
        icon_ids = (wintypes.UINT * 1)()
        n = ctypes.windll.user32.PrivateExtractIconsW(
            expanded, icon_idx, size, size, hicons, icon_ids, 1, 0
        )
        if n > 0 and hicons[0]:
            b = _hicon_to_png_bytes(hicons[0], size)
            if b:
                return b
    except Exception as e:
        logger.debug(f"PrivateExtractIconsW failed for {expanded}: {e}")

    # Method 2: SHGetFileInfoW
    try:
        sfi = SHFILEINFOW()
        res = ctypes.windll.shell32.SHGetFileInfoW(
            expanded, 0, ctypes.byref(sfi), ctypes.sizeof(SHFILEINFOW), 0x100
        )
        if res and sfi.hIcon:
            b = _hicon_to_png_bytes(sfi.hIcon, size)
            if b:
                return b
    except Exception as e:
        logger.debug(f"SHGetFileInfoW failed for {expanded}: {e}")

    return None


def extract_shortcut_icon(lnk_path: str, size: int = 32) -> Optional[bytes]:
    """
    Resolve a Windows shortcut (.lnk) and extract its true icon.
    Respects explicit IconLocation (e.g. Valorant, Chrome, Edge), TargetPath,
    launcher targets (e.g. RiotClientServices.exe -> Valorant.ico), and Shell icons.
    """
    if not os.path.exists(lnk_path):
        return None

    # 1. Resolve shortcut metadata via COM
    info = None
    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        sc = shell.CreateShortcut(lnk_path)
        info = {
            "target": sc.TargetPath or "",
            "icon": sc.IconLocation or "",
            "args": sc.Arguments or "",
            "desc": sc.Description or "",
        }
    except Exception:
        try:
            import comtypes.client.dynamic
            shell = comtypes.client.dynamic.Dispatch("WScript.Shell")
            sc = shell.CreateShortcut(lnk_path)
            info = {
                "target": sc.TargetPath or "",
                "icon": sc.IconLocation or "",
                "args": sc.Arguments or "",
                "desc": sc.Description or "",
            }
        except Exception:
            pass

    # 2. Check explicit IconLocation first (crucial for Valorant, Chrome, Edge)
    if info and info.get("icon"):
        loc_path, loc_idx = parse_icon_location(info["icon"])
        if loc_path:
            exp_loc = os.path.expandvars(loc_path)
            if os.path.exists(exp_loc):
                if exp_loc.lower().endswith(".ico"):
                    b = extract_ico_file(exp_loc, size)
                    if b:
                        return b
                b = extract_pe_icon(exp_loc, loc_idx, size)
                if b:
                    return b

    # 3. Special handling for launchers (e.g. Riot Client for Valorant)
    lnk_name_lower = os.path.basename(lnk_path).lower()
    target_lower = (info.get("target") if info else "").lower()
    args_lower = (info.get("args") if info else "").lower()

    if "riot" in target_lower or "riot" in lnk_name_lower or "valorant" in lnk_name_lower or "valorant" in args_lower:
        # Check standard Riot game metadata icon locations
        riot_meta_candidates = [
            os.path.expandvars(r"%ProgramData%\Riot Games\Metadata\valorant.live\valorant.live.ico"),
            r"C:\ProgramData\Riot Games\Metadata\valorant.live\valorant.live.ico",
        ]
        for rc in riot_meta_candidates:
            if os.path.exists(rc):
                b = extract_ico_file(rc, size)
                if b:
                    return b

    # 4. Extract from TargetPath if exists
    if info and info.get("target"):
        target_path = os.path.expandvars(info["target"])
        if os.path.exists(target_path):
            if target_path.lower().endswith(".ico"):
                b = extract_ico_file(target_path, size)
                if b:
                    return b
            if target_path.lower().endswith((".exe", ".dll")):
                b = extract_pe_icon(target_path, 0, size)
                if b:
                    return b

    # 5. Extract directly from the .lnk file via SHGetFileInfoW
    try:
        sfi = SHFILEINFOW()
        res = ctypes.windll.shell32.SHGetFileInfoW(
            lnk_path, 0, ctypes.byref(sfi), ctypes.sizeof(SHFILEINFOW), 0x100
        )
        if res and sfi.hIcon:
            b = _hicon_to_png_bytes(sfi.hIcon, size)
            if b:
                return b
    except Exception as e:
        logger.debug(f"Direct shortcut SHGetFileInfoW failed for {lnk_path}: {e}")

    return None


def extract_uwp_icon(target_or_appid: str, size: int = 32) -> Optional[bytes]:
    """Extract icon for UWP packaged applications using IShellItemImageFactory."""
    if not _IS_WINDOWS or not target_or_appid:
        return None

    clean_target = str(target_or_appid).strip()
    if clean_target.lower().startswith("explorer.exe "):
        clean_target = clean_target[13:].strip()

    if not clean_target.lower().startswith("shell:appsfolder\\"):
        # Format as shell:AppsFolder\<AppID>
        clean_target = f"shell:AppsFolder\\{clean_target}"
    else:
        # Ensure exact capitalization
        clean_target = f"shell:AppsFolder\\{clean_target[17:]}"

    if IShellItemImageFactory is not None:
        try:
            ctypes.windll.ole32.CoInitialize(None)
            factory = ctypes.POINTER(IShellItemImageFactory)()
            iid = IShellItemImageFactory._iid_
            hr = SHCreateItemFromParsingName(
                clean_target, None, ctypes.byref(iid), ctypes.byref(factory)
            )
            if hr == 0 and factory:
                hbm = factory.GetImage(SIZE(size, size), 0)
                if hbm:
                    b = _hbitmap_to_png_bytes(hbm, size)
                    ctypes.windll.gdi32.DeleteObject(hbm)
                    if b:
                        return b
        except Exception as e:
            logger.debug(f"IShellItemImageFactory failed for {clean_target}: {e}")

    return None


def resolve_executable_path(path_or_cmd: str) -> Optional[str]:
    """Resolve an application path or command into a real executable or shortcut on disk."""
    if not path_or_cmd:
        return None

    raw = str(path_or_cmd).strip().strip('"').strip("'")
    if not raw:
        return None

    # Handle IconLocation comma index
    if "," in raw:
        p, _ = parse_icon_location(raw)
        if p and os.path.exists(os.path.expandvars(p)):
            return os.path.expandvars(p)

    expanded = os.path.expandvars(raw)

    # 1. Direct file check
    if os.path.exists(expanded):
        if expanded.lower().endswith((".cmd", ".bat")):
            dir_name = os.path.dirname(expanded)
            base_no_ext = os.path.splitext(os.path.basename(expanded))[0]
            cand1 = os.path.join(dir_name, f"{base_no_ext}.exe")
            if os.path.exists(cand1):
                return cand1
            cand2 = os.path.normpath(os.path.join(dir_name, "..", "Code.exe"))
            if os.path.exists(cand2):
                return cand2
        return expanded

    # 2. Check shutil.which
    which_path = shutil.which(raw)
    if which_path and os.path.exists(which_path):
        if which_path.lower().endswith((".cmd", ".bat")):
            dir_name = os.path.dirname(which_path)
            base_no_ext = os.path.splitext(os.path.basename(which_path))[0]
            cand1 = os.path.join(dir_name, f"{base_no_ext}.exe")
            if os.path.exists(cand1):
                return cand1
            cand2 = os.path.normpath(os.path.join(dir_name, "..", "Code.exe"))
            if os.path.exists(cand2):
                return cand2
        return which_path

    # 3. Handle shell:AppsFolder\...
    if raw.lower().startswith("shell:appsfolder\\") or raw.lower().startswith("explorer.exe shell:appsfolder\\"):
        return raw

    # 4. Check common Windows Application folders
    common_roots = [
        os.path.expandvars(r"%LOCALAPPDATA%\Programs"),
        os.path.expandvars(r"%ProgramFiles%"),
        os.path.expandvars(r"%ProgramFiles(x86)%"),
        os.path.expandvars(r"%WINDIR%\System32"),
        os.path.expandvars(r"%WINDIR%"),
    ]
    for r in common_roots:
        cand = os.path.join(r, raw if raw.lower().endswith(".exe") else f"{raw}.exe")
        if os.path.exists(cand):
            return cand

    return None


def get_icon_png_bytes(path_or_cmd: str, size: int = 32) -> Optional[bytes]:
    """Retrieve raw PNG bytes for an application or file icon, using disk/memory cache."""
    if not path_or_cmd:
        return None

    raw = str(path_or_cmd).strip().strip('"').strip("'")
    if not raw:
        return None

    # Compute cache key based on path + file mtime
    target = resolve_executable_path(raw) or raw
    mtime = 0
    try:
        # If target has a comma index, strip for mtime
        file_to_check, _ = parse_icon_location(target)
        if file_to_check and os.path.exists(file_to_check):
            mtime = int(os.path.getmtime(file_to_check))
    except Exception:
        pass

    cache_hash = hashlib.md5(f"{target.lower()}_{mtime}_{size}".encode("utf-8")).hexdigest()
    disk_path = os.path.join(_DISK_CACHE_DIR, f"{cache_hash}.png")

    # Check disk cache first
    if os.path.exists(disk_path):
        try:
            with open(disk_path, "rb") as f:
                return f.read()
        except Exception:
            pass

    # Extract icon using appropriate strategy
    png_bytes = None
    target_lower = target.lower()

    # Strategy 1: Windows Shortcut (.lnk)
    if target_lower.endswith(".lnk"):
        png_bytes = extract_shortcut_icon(target, size)

    # Strategy 2: Standalone .ico file (or IconLocation with .ico)
    if not png_bytes and ".ico" in target_lower:
        ico_file, _ = parse_icon_location(target)
        if ico_file and os.path.exists(ico_file):
            png_bytes = extract_ico_file(ico_file, size)

    # Strategy 3: UWP / Store App (shell:AppsFolder)
    if not png_bytes and "shell:appsfolder" in target_lower:
        png_bytes = extract_uwp_icon(target, size)

    # Strategy 4: PE Executable or DLL
    if not png_bytes:
        exe_file, icon_idx = parse_icon_location(target)
        if exe_file and os.path.exists(exe_file):
            png_bytes = extract_pe_icon(exe_file, icon_idx, size)

    # Strategy 5: Generic Windows file fallback via SHGetFileInfoW
    if not png_bytes and os.path.exists(target):
        try:
            sfi = SHFILEINFOW()
            res = ctypes.windll.shell32.SHGetFileInfoW(
                target, 0, ctypes.byref(sfi), ctypes.sizeof(SHFILEINFOW), 0x100
            )
            if res and sfi.hIcon:
                png_bytes = _hicon_to_png_bytes(sfi.hIcon, size)
        except Exception:
            pass

    if png_bytes:
        try:
            with open(disk_path, "wb") as f:
                f.write(png_bytes)
        except Exception as e:
            logger.debug(f"Failed writing icon disk cache {disk_path}: {e}")
        return png_bytes

    return None


def get_icon_data_url(path_or_cmd: str, size: int = 32) -> Optional[str]:
    """
    Retrieve data URL (data:image/png;base64,...) for an application or file icon.
    Ultra-fast: checks in-memory cache first (<0.01ms), then disk cache (<0.1ms).
    """
    if not path_or_cmd:
        return None

    norm_key = str(path_or_cmd).strip().lower()
    with _MEM_CACHE_LOCK:
        if norm_key in _MEM_CACHE:
            return _MEM_CACHE[norm_key]

    png_bytes = get_icon_png_bytes(path_or_cmd, size)
    if not png_bytes:
        return None

    b64 = base64.b64encode(png_bytes).decode("ascii")
    data_url = f"data:image/png;base64,{b64}"

    with _MEM_CACHE_LOCK:
        _MEM_CACHE[norm_key] = data_url
        target = resolve_executable_path(path_or_cmd)
        if target:
            _MEM_CACHE[target.lower()] = data_url

    return data_url


def preload_icons(paths_or_items: List[dict | str], size: int = 32) -> None:
    """Pre-extract and cache icons in the background during indexing."""
    def _worker():
        for it in paths_or_items:
            try:
                if isinstance(it, dict):
                    p = it.get("path") or it.get("target") or it.get("command")
                else:
                    p = it
                if p:
                    get_icon_data_url(p, size)
            except Exception:
                continue

    t = threading.Thread(target=_worker, daemon=True, name="omega-icon-preloader")
    t.start()
