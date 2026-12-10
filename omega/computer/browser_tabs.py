"""
Omega Browser Tab Capture & Restoration Engine

Inspects running Chromium-family browser windows (Microsoft Edge, Google Chrome,
Brave) on Windows using UI Automation + Chromium profile metadata (History SQLite,
readable SNSS Session/Tabs files, and Bookmarks) to record open tab URLs, tab
ordering, active tab index, and window grouping—without copying cookies, passwords,
or auth databases and without requiring browser extensions.
"""

from __future__ import annotations

import glob
import json
import logging
import os
import re
import shutil
import sqlite3
import struct
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

logger = logging.getLogger("omega.browser_tabs")

# Thread lock to serialize COM/UIA access cleanly across FastAPI threads
_UIA_LOCK = threading.Lock()

SUPPORTED_BROWSERS: Dict[str, Dict[str, Any]] = {
    "msedge": {
        "id": "edge",
        "name": "Microsoft Edge",
        "exes": ("msedge.exe", "msedge"),
        "user_data": os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\User Data"),
    },
    "chrome": {
        "id": "chrome",
        "name": "Google Chrome",
        "exes": ("chrome.exe", "chrome"),
        "user_data": os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\User Data"),
    },
    "brave": {
        "id": "brave",
        "name": "Brave",
        "exes": ("brave.exe", "brave"),
        "user_data": os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\User Data"),
    },
}

_BROWSER_ALIAS_TO_KEY: Dict[str, str] = {
    "edge": "msedge",
    "msedge": "msedge",
    "msedge.exe": "msedge",
    "microsoft edge": "msedge",
    "chrome": "chrome",
    "chrome.exe": "chrome",
    "google chrome": "chrome",
    "brave": "brave",
    "brave.exe": "brave",
    "brave browser": "brave",
}

_UIA_SUFFIX_PATTERNS = [
    re.compile(r"\s*-\s*(?:High\s+)?Memory usage\s*-\s*[\d.,]+\s*(?:KB|MB|GB)$", re.IGNORECASE),
    re.compile(r"\s*-\s*(?:Inactive|Sleeping)\s+tab(?:\s*-\s*[\d.,]+\s*(?:KB|MB|GB)\s*(?:freed(?:\s+up)?|saved))?$", re.IGNORECASE),
    re.compile(
        r"\s*-\s*(?:Audio playing|Playing audio|Audio muted|Muted|Recording|"
        r"Using camera|Using microphone|Sharing(?: this| your)? screen|"
        r"Picture-in-Picture|High memory usage)$",
        re.IGNORECASE,
    ),
]

_NOTIFICATION_PREFIX_RE = re.compile(r"^\(\d+\)\s*")

_NEW_TAB_TITLES = {
    "",
    "new tab",
    "new inprivate tab",
    "new incognito tab",
    "new private tab",
    "inprivate",
    "incognito",
}

_BLOCKED_URL_SCHEMES = {
    "edge",
    "chrome",
    "brave",
    "about",
    "javascript",
    "data",
    "vbscript",
    "chrome-extension",
    "extension",
    "devtools",
    "view-source",
}


def identify_browser(
    app_name: Optional[str] = None,
    exe_path: Optional[str] = None,
    target: Optional[str] = None,
) -> Optional[str]:
    """Return canonical browser ID ('edge', 'chrome', 'brave') or None if not a supported browser."""
    candidates = []
    for raw in (exe_path, target, app_name):
        if not raw:
            continue
        s = str(raw).strip().strip('"')
        if not s:
            continue
        candidates.append(s.lower())
        base = os.path.basename(s).lower()
        if base:
            candidates.append(base)
            candidates.append(base.removesuffix(".exe"))

    for c in candidates:
        key = _BROWSER_ALIAS_TO_KEY.get(c)
        if key:
            return SUPPORTED_BROWSERS[key]["id"]
    return None


def _browser_config_by_id(browser_id: str) -> Optional[Dict[str, Any]]:
    for cfg in SUPPORTED_BROWSERS.values():
        if cfg["id"] == browser_id:
            return cfg
    return None


def clean_uia_tab_title(raw_title: Optional[str]) -> str:
    """Strip Edge/Chrome/Brave UIA status suffixes (Memory usage, Inactive tab, Audio, etc.)."""
    title = (raw_title or "").strip()
    if not title:
        return ""
    prev = None
    while prev != title:
        prev = title
        for pat in _UIA_SUFFIX_PATTERNS:
            title = pat.sub("", title).strip()
    return title


def strip_notification_prefix(title: str) -> str:
    """Strip unread count prefixes such as '(12) YouTube' -> 'YouTube'."""
    return _NOTIFICATION_PREFIX_RE.sub("", (title or "").strip()).strip()


def normalize_url(raw_url: Optional[str]) -> Optional[str]:
    """
    Validate and normalize a tab URL to http(s):// form.
    Rejects empty strings, internal browser pages (edge://, chrome://, about:blank),
    and unsafe schemes. Returns None if invalid/internal.
    """
    if not raw_url:
        return None
    url = str(raw_url).strip()
    if not url or any(ch in url for ch in ("\r", "\n", "\0")):
        return None

    lower = url.lower()
    if lower in ("about:blank", "about:srcdoc"):
        return None

    if "://" in url:
        parsed = urlparse(url)
        scheme = (parsed.scheme or "").lower()
        if scheme not in ("http", "https"):
            return None
        if not parsed.netloc:
            return None
        return url

    # Check scheme:foo forms like javascript: or edge:settings
    if ":" in url.split("/", 1)[0]:
        maybe_scheme = url.split(":", 1)[0].lower()
        if maybe_scheme in _BLOCKED_URL_SCHEMES:
            return None
        # Could be host:port (e.g. localhost:3000/foo)
        host_only, _, port_part = url.split("/", 1)[0].partition(":")
        if not port_part.isdigit():
            return None

    # Address bar omits 'https://' for typed/current URLs (e.g. 'youtube.com/watch?v=...')
    if " " in url:
        return None
    host_port = url.split("/", 1)[0]
    host = host_port.split(":", 1)[0].lower()
    if not host or ("." not in host and host != "localhost"):
        return None

    scheme = "http" if host in ("localhost", "127.0.0.1") else "https"
    candidate = f"{scheme}://{url}"
    parsed = urlparse(candidate)
    if not parsed.netloc:
        return None
    return candidate


def _load_uiautomation():
    """Import comtypes + UIAutomationClient safely, handling frozen/PyInstaller environments."""
    import comtypes
    import comtypes.client

    try:
        from comtypes.gen import UIAutomationClient as uia
        return comtypes, uia
    except ImportError:
        try:
            from jarvis.paths import get_log_dir
            gen_dir = os.path.join(get_log_dir(), "comtypes_gen")
            os.makedirs(gen_dir, exist_ok=True)
            comtypes.client.gen_dir = gen_dir
        except Exception:
            pass
        uia = comtypes.client.GetModule("UIAutomationCore.dll")
        return comtypes, uia


def _iter_profile_dirs(user_data_dir: str) -> List[str]:
    """Return existing Chromium profile directories (Default, Profile *) inside User Data."""
    if not user_data_dir or not os.path.isdir(user_data_dir):
        return []
    profiles: List[str] = []
    try:
        for name in os.listdir(user_data_dir):
            if name == "Default" or name.startswith("Profile "):
                full = os.path.join(user_data_dir, name)
                if os.path.isdir(full):
                    profiles.append(full)
    except OSError:
        return []
    profiles.sort(key=lambda p: (0 if os.path.basename(p) == "Default" else 1, os.path.basename(p)))
    return profiles


def _read_file_shared(path: str) -> bytes:
    """
    Read file bytes with Win32 FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE
    so live Chromium Sessions/Tabs files remain readable while the browser runs.
    """
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateFileW.restype = wintypes.HANDLE
            handle = k32.CreateFileW(
                str(path),
                0x80000000,  # GENERIC_READ
                1 | 2 | 4,   # FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE
                None,
                3,           # OPEN_EXISTING
                0x80,        # FILE_ATTRIBUTE_NORMAL
                None,
            )
            invalid = wintypes.HANDLE(-1).value
            if handle and handle != invalid:
                try:
                    chunks = []
                    buf = ctypes.create_string_buffer(65536)
                    bytes_read = wintypes.DWORD(0)
                    while k32.ReadFile(handle, buf, 65536, ctypes.byref(bytes_read), None):
                        if bytes_read.value == 0:
                            break
                        chunks.append(buf.raw[: bytes_read.value])
                    return b"".join(chunks)
                finally:
                    k32.CloseHandle(handle)
        except Exception:
            pass

    with open(path, "rb") as f:
        return f.read()


def _parse_snss_navigations(snss_path: str) -> List[Tuple[str, str]]:
    """
    Parse Chromium SNSS Session/Tabs binary file for (title, url) navigations.
    Uses best-effort parsing for SNSS command IDs 1 (v1) and 6 (v3 UpdateTabNavigation).
    """
    try:
        data = _read_file_shared(snss_path)
    except OSError:
        return []

    if len(data) < 8 or data[:4] != b"SNSS":
        return []

    results: List[Tuple[str, str]] = []
    pos = 8
    total = len(data)

    while pos + 2 <= total:
        size = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        if size == 0 or pos + size > total:
            break
        rec = data[pos : pos + size]
        pos += size
        if not rec:
            continue
        cmd_id = rec[0]
        if cmd_id not in (1, 6) or len(rec) < 17:
            continue

        try:
            p = 1
            _pickle_len = struct.unpack_from("<I", rec, p)[0]
            p += 4
            _tab_id, _nav_idx, url_len = struct.unpack_from("<iiI", rec, p)
            p += 12
            if url_len <= 0 or url_len > 8192 or p + url_len > len(rec):
                continue
            raw_url = rec[p : p + url_len].decode("utf-8", errors="ignore")
            p += ((url_len + 3) // 4) * 4
            if p + 4 > len(rec):
                continue
            title_chars = struct.unpack_from("<I", rec, p)[0]
            p += 4
            if title_chars > 2048 or p + title_chars * 2 > len(rec):
                continue
            raw_title = rec[p : p + title_chars * 2].decode("utf-16le", errors="ignore")
            norm = normalize_url(raw_url)
            if norm and raw_title.strip():
                results.append((raw_title.strip(), norm))
        except (struct.error, ValueError):
            continue

    return results


def _read_history_entries_for_profile(profile_dir: str) -> List[Tuple[str, str, int]]:
    """
    Safely temp-copy Chromium History SQLite DB (+ journal/wal if present) and read
    recent (title, url, last_visit_time) rows without touching cookies/passwords.
    """
    hist_path = os.path.join(profile_dir, "History")
    if not os.path.isfile(hist_path):
        return []

    tmp_base = os.path.join(
        tempfile.gettempdir(),
        f"omega_tab_hist_{os.getpid()}_{int(time.time() * 1000)}_{threading.get_ident()}.db",
    )
    rows_out: List[Tuple[str, str, int]] = []
    try:
        shutil.copy2(hist_path, tmp_base)
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = hist_path + suffix
            if os.path.isfile(sidecar):
                try:
                    shutil.copy2(sidecar, tmp_base + suffix)
                except OSError:
                    pass

        conn = sqlite3.connect(tmp_base, timeout=2.0)
        try:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT url, title, last_visit_time
                FROM urls
                WHERE url LIKE 'http://%' OR url LIKE 'https://%'
                ORDER BY last_visit_time DESC
                LIMIT 2000
                """
            )
            for raw_url, raw_title, last_visit in cur.fetchall():
                norm = normalize_url(raw_url)
                if norm and raw_title:
                    rows_out.append((raw_title.strip(), norm, int(last_visit or 0)))
        finally:
            conn.close()
    except Exception as e:
        logger.debug(f"Could not read browser History at {hist_path}: {e}")
    finally:
        for suffix in ("", "-journal", "-wal", "-shm"):
            p = tmp_base + suffix
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    return rows_out


def _read_bookmarks_for_profile(profile_dir: str) -> List[Tuple[str, str]]:
    """Read (title, url) pairs from a Chromium Bookmarks JSON file."""
    bm_path = os.path.join(profile_dir, "Bookmarks")
    if not os.path.isfile(bm_path):
        return []
    out: List[Tuple[str, str]] = []
    try:
        with open(bm_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        roots = data.get("roots", {})

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                if node.get("type") == "url":
                    norm = normalize_url(node.get("url"))
                    name = (node.get("name") or "").strip()
                    if norm and name:
                        out.append((name, norm))
                for child in node.get("children", []):
                    walk(child)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        for key in ("bookmark_bar", "other", "synced"):
            if key in roots:
                walk(roots[key])
    except Exception as e:
        logger.debug(f"Could not read Bookmarks at {bm_path}: {e}")
    return out


class _TitleUrlIndex:
    """Fast lookup structure mapping Chromium tab titles to their most likely recent URL."""

    def __init__(self, browser_id: str) -> None:
        self.browser_id = browser_id
        self.exact: Dict[str, str] = {}
        self.stripped: Dict[str, str] = {}
        self.ordered_entries: List[Tuple[str, str, str]] = []  # (exact_lower, stripped_lower, url)
        self._build()

    def _add(self, title: str, url: str) -> None:
        clean = clean_uia_tab_title(title)
        if not clean:
            return
        low = clean.lower()
        stripped = strip_notification_prefix(clean).lower()
        if low not in self.exact:
            self.exact[low] = url
        if stripped and stripped not in self.stripped:
            self.stripped[stripped] = url
        self.ordered_entries.append((low, stripped, url))

    def _build(self) -> None:
        cfg = _browser_config_by_id(self.browser_id)
        if not cfg:
            return
        profiles = _iter_profile_dirs(cfg.get("user_data", ""))
        if not profiles:
            return

        # 1. Recent History SQLite across profiles (sorted globally by last_visit_time desc)
        all_hist: List[Tuple[str, str, int]] = []
        for prof in profiles:
            all_hist.extend(_read_history_entries_for_profile(prof))
        all_hist.sort(key=lambda row: row[2], reverse=True)
        for title, url, _ts in all_hist:
            self._add(title, url)

        # 2. Readable SNSS Session_* / Tabs_* files (reverse mtime, reverse order inside file)
        snss_files: List[str] = []
        for prof in profiles:
            sess_dir = os.path.join(prof, "Sessions")
            if os.path.isdir(sess_dir):
                for pattern in ("Session_*", "Tabs_*"):
                    snss_files.extend(glob.glob(os.path.join(sess_dir, pattern)))
        snss_files.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)
        for sp in snss_files[:8]:
            navs = _parse_snss_navigations(sp)
            for title, url in reversed(navs):
                self._add(title, url)

        # 3. Bookmarks fallback
        for prof in profiles:
            for title, url in _read_bookmarks_for_profile(prof):
                self._add(title, url)

    def resolve(self, tab_title: str) -> Optional[str]:
        clean = clean_uia_tab_title(tab_title)
        if not clean:
            return None
        low = clean.lower()
        if low in _NEW_TAB_TITLES:
            return None

        if low in self.exact:
            return self.exact[low]

        stripped = strip_notification_prefix(clean).lower()
        if stripped in self.stripped:
            return self.stripped[stripped]
        if stripped in self.exact:
            return self.exact[stripped]

        # Strict prefix match ONLY for long truncated titles (avoid bogus short matches like 'Welcome' -> 'Welcome to Python.org')
        trim = stripped.rstrip(".… ").strip()
        if len(trim) >= 15:
            for cand_exact, cand_stripped, url in self.ordered_entries:
                if cand_exact.startswith(trim) or cand_stripped.startswith(trim):
                    if len(trim) / max(1, len(cand_stripped)) >= 0.65:
                        return url
                if (
                    len(cand_stripped) >= 15
                    and cand_stripped.endswith(("...", "…"))
                    and stripped.startswith(cand_stripped.rstrip(".… ").strip())
                ):
                    return url

        return None


def _find_address_bar_element(root, iuia, uia):
    """Locate the Address Bar Edit element inside a Chromium UIA root."""
    cond_edit = iuia.CreatePropertyCondition(
        uia.UIA_ControlTypePropertyId,
        uia.UIA_EditControlTypeId,
    )
    edits = root.FindAll(uia.TreeScope_Descendants, cond_edit)
    if not edits:
        return None
    for i in range(edits.Length):
        ed = edits.GetElement(i)
        try:
            ed_name = (ed.CurrentName or "").lower()
            ed_auto = (ed.CurrentAutomationId or "")
            if "address" in ed_name or "search bar" in ed_name or ed_auto == "view_1022":
                return ed
        except Exception:
            continue
    return None


def _read_address_bar_url(addr_el, uia) -> Optional[str]:
    if not addr_el:
        return None
    try:
        vp = addr_el.GetCurrentPattern(uia.UIA_ValuePatternId).QueryInterface(
            uia.IUIAutomationValuePattern
        )
        return normalize_url(vp.CurrentValue)
    except Exception:
        return None


def _inspect_hwnd_uia(
    hwnd: int,
    resolve_tab_indices: Optional[List[int]] = None,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    Use Windows UI Automation to inspect a single Chromium browser window HWND.
    Returns (tabs_raw, active_address_url).
    When `resolve_tab_indices` is provided, briefly activates ONLY those unresolved
    tab indices to read their live Address Bar URLs and immediately restores the original
    active tab.
    """
    if not hwnd:
        return [], None

    with _UIA_LOCK:
        comtypes, uia = _load_uiautomation()
        co_init = False
        try:
            comtypes.CoInitialize()
            co_init = True
        except OSError:
            pass

        try:
            iuia = comtypes.CoCreateInstance(
                uia.CUIAutomation._reg_clsid_,
                interface=uia.IUIAutomation,
            )
            root = iuia.ElementFromHandle(hwnd)
            if not root:
                return [], None

            addr_el = _find_address_bar_element(root, iuia, uia)
            address_url: Optional[str] = _read_address_bar_url(addr_el, uia)

            # Tab items in visual order
            cond_tab = iuia.CreatePropertyCondition(
                uia.UIA_ControlTypePropertyId,
                uia.UIA_TabItemControlTypeId,
            )
            tab_elems = root.FindAll(uia.TreeScope_Descendants, cond_tab)
            tabs: List[Dict[str, Any]] = []
            tab_elem_refs: List[Any] = []
            orig_selected_elem = None

            if tab_elems:
                for i in range(tab_elems.Length):
                    el = tab_elems.GetElement(i)
                    try:
                        raw_title = (el.CurrentName or "").strip()
                        title = clean_uia_tab_title(raw_title)
                        if not title and not raw_title:
                            continue
                        is_selected = False
                        try:
                            sp = el.GetCurrentPattern(uia.UIA_SelectionItemPatternId).QueryInterface(
                                uia.IUIAutomationSelectionItemPattern
                            )
                            is_selected = bool(sp.CurrentIsSelected)
                            if is_selected and orig_selected_elem is None:
                                orig_selected_elem = sp
                        except Exception:
                            pass
                        tab_elem_refs.append(el)
                        tabs.append(
                            {
                                "index": len(tabs),
                                "raw_title": raw_title,
                                "title": title or raw_title,
                                "active": is_selected,
                            }
                        )
                    except Exception:
                        continue

            if resolve_tab_indices and addr_el and tab_elem_refs:
                switched = False
                try:
                    for idx in resolve_tab_indices:
                        if 0 <= idx < len(tab_elem_refs) and not tabs[idx].get("active"):
                            try:
                                sp = tab_elem_refs[idx].GetCurrentPattern(
                                    uia.UIA_SelectionItemPatternId
                                ).QueryInterface(uia.IUIAutomationSelectionItemPattern)
                                sp.Select()
                                switched = True
                                time.sleep(0.08)
                                live_url = _read_address_bar_url(addr_el, uia)
                                if live_url:
                                    tabs[idx]["live_url"] = live_url
                            except Exception:
                                continue
                finally:
                    if switched and orig_selected_elem is not None:
                        try:
                            orig_selected_elem.Select()
                        except Exception:
                            pass

            return tabs, address_url
        except Exception as e:
            logger.debug(f"UIA browser inspection failed for hwnd={hwnd}: {e}")
            return [], None
        finally:
            if co_init:
                try:
                    comtypes.CoUninitialize()
                except Exception:
                    pass


def capture_browser_windows_tabs(
    windows: List[Dict[str, Any]],
    resolve_missing_via_uia: bool = True,
) -> None:
    """
    Enrich browser window dicts in-place with:
      - 'browser': 'edge' | 'chrome' | 'brave'
      - 'tabs': [{'index': int, 'title': str, 'url': str | None, 'active': bool}, ...]
      - 'active_tab_index': int | None
    Only builds the title->URL index once per browser present in `windows`.
    """
    indices: Dict[str, _TitleUrlIndex] = {}

    for win in windows:
        browser_id = identify_browser(
            app_name=win.get("app"),
            exe_path=win.get("exe"),
            target=win.get("target"),
        )
        if not browser_id:
            continue

        hwnd = win.get("hwnd")
        if not hwnd:
            continue

        raw_tabs, address_url = _inspect_hwnd_uia(int(hwnd))
        if not raw_tabs and not address_url:
            continue

        if browser_id not in indices:
            indices[browser_id] = _TitleUrlIndex(browser_id)
        url_index = indices[browser_id]

        active_idx: Optional[int] = None
        enriched_tabs: List[Dict[str, Any]] = []
        unresolved_indices: List[int] = []

        for idx, t in enumerate(raw_tabs):
            title = t.get("title") or ""
            is_active = bool(t.get("active"))
            if is_active and active_idx is None:
                active_idx = idx

            resolved_url: Optional[str] = None
            if is_active and address_url:
                resolved_url = address_url
            else:
                resolved_url = url_index.resolve(title)

            if not resolved_url and not is_active and title.lower() not in _NEW_TAB_TITLES:
                unresolved_indices.append(idx)

            enriched_tabs.append(
                {
                    "index": idx,
                    "title": title,
                    "url": resolved_url,
                    "active": is_active,
                }
            )

        # If any background non-blank tabs aren't flushed to History/Sessions yet, read live AddressBar via UIA
        if (
            resolve_missing_via_uia
            and unresolved_indices
            and len(unresolved_indices) <= 12
            and (win.get("state") or "normal") != "minimized"
        ):
            live_tabs, _ = _inspect_hwnd_uia(int(hwnd), resolve_tab_indices=unresolved_indices)
            for idx in unresolved_indices:
                if idx < len(live_tabs) and live_tabs[idx].get("live_url"):
                    enriched_tabs[idx]["url"] = live_tabs[idx]["live_url"]

        # Fallback for single-window PWAs / popup browsers with AddressBar but no TabItem
        if not enriched_tabs and address_url:
            enriched_tabs.append(
                {
                    "index": 0,
                    "title": (win.get("title") or address_url).strip(),
                    "url": address_url,
                    "active": True,
                }
            )
            active_idx = 0

        if enriched_tabs:
            win["browser"] = browser_id
            win["tabs"] = enriched_tabs
            if active_idx is not None:
                win["active_tab_index"] = active_idx


def extract_restorable_tab_urls(tabs: Optional[List[Dict[str, Any]]]) -> List[str]:
    """Return validated, ordered list of http(s) URLs from a window's captured `tabs` list."""
    if not tabs or not isinstance(tabs, list):
        return []

    ordered = sorted(
        enumerate(tabs),
        key=lambda item: (item[1].get("index", item[0]) if isinstance(item[1], dict) else item[0]),
    )
    urls: List[str] = []
    for _pos, entry in ordered:
        if isinstance(entry, str):
            norm = normalize_url(entry)
        elif isinstance(entry, dict):
            norm = normalize_url(entry.get("url"))
        else:
            norm = None
        if norm:
            urls.append(norm)
    return urls


def get_restorable_active_tab_position(
    tabs: Optional[List[Dict[str, Any]]],
    explicit_active_index: Optional[int] = None,
) -> Optional[int]:
    """
    Map the saved active tab (including any skipped 'New Tab' entries without URLs)
    to its 0-based index among the restorable URLs passed to `--new-window`.
    """
    if not tabs or not isinstance(tabs, list):
        return None

    ordered = sorted(
        enumerate(tabs),
        key=lambda item: (item[1].get("index", item[0]) if isinstance(item[1], dict) else item[0]),
    )
    restorable_pos = 0
    for orig_pos, entry in ordered:
        is_dict = isinstance(entry, dict)
        raw_url = entry.get("url") if is_dict else entry
        norm = normalize_url(raw_url if isinstance(raw_url, str) else None)
        if not norm:
            continue
        orig_index = entry.get("index", orig_pos) if is_dict else orig_pos
        is_active = bool(entry.get("active")) if is_dict else False
        if is_active or (explicit_active_index is not None and orig_index == explicit_active_index):
            return restorable_pos
        restorable_pos += 1
    return None


def _norm_url_for_compare(url: str) -> str:
    """Normalize trailing slash differences when comparing open tabs against saved URLs."""
    try:
        p = urlparse(url)
        host = p.netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        path = p.path.rstrip("/") or "/"
        q = f"?{p.query}" if p.query else ""
        return f"{host}{path}{q}".lower()
    except Exception:
        return url.strip().rstrip("/").lower()


def find_existing_browser_window_for_tabs(
    browser_id: str,
    target_urls: List[str],
    open_windows: Optional[List[Dict[str, Any]]] = None,
) -> Optional[int]:
    """
    Return the HWND of an existing visible browser window that already has all `target_urls`
    open (to avoid spawning duplicate browser windows when restoring an already-active session).
    """
    if not target_urls or not browser_id:
        return None

    if open_windows is None:
        from jarvis.actions import get_open_windows
        open_windows = get_open_windows()

    browser_windows = [
        dict(w)
        for w in open_windows
        if identify_browser(app_name=w.get("app"), exe_path=w.get("exe")) == browser_id
    ]
    if not browser_windows:
        return None

    capture_browser_windows_tabs(browser_windows, resolve_missing_via_uia=False)
    wanted = [_norm_url_for_compare(u) for u in target_urls]
    wanted_set = set(wanted)

    for bw in browser_windows:
        existing_tabs = bw.get("tabs") or []
        existing_urls = [
            _norm_url_for_compare(t["url"])
            for t in existing_tabs
            if isinstance(t, dict) and t.get("url")
        ]
        if wanted_set and wanted_set.issubset(set(existing_urls)):
            return bw.get("hwnd")
    return None


def select_browser_tab(hwnd: int, tab_index: int) -> bool:
    """Activate tab at 0-based `tab_index` in a Chromium browser window via UI Automation."""
    if not hwnd or tab_index < 0:
        return False

    with _UIA_LOCK:
        comtypes, uia = _load_uiautomation()
        co_init = False
        try:
            comtypes.CoInitialize()
            co_init = True
        except OSError:
            pass

        try:
            iuia = comtypes.CoCreateInstance(
                uia.CUIAutomation._reg_clsid_,
                interface=uia.IUIAutomation,
            )
            root = iuia.ElementFromHandle(hwnd)
            if not root:
                return False

            cond_tab = iuia.CreatePropertyCondition(
                uia.UIA_ControlTypePropertyId,
                uia.UIA_TabItemControlTypeId,
            )
            tab_elems = root.FindAll(uia.TreeScope_Descendants, cond_tab)
            if not tab_elems or tab_index >= tab_elems.Length:
                return False

            target_el = tab_elems.GetElement(tab_index)
            sp = target_el.GetCurrentPattern(uia.UIA_SelectionItemPatternId).QueryInterface(
                uia.IUIAutomationSelectionItemPattern
            )
            if not sp.CurrentIsSelected:
                sp.Select()
            return True
        except Exception as e:
            logger.debug(f"Could not select tab {tab_index} for hwnd={hwnd}: {e}")
            return False
        finally:
            if co_init:
                try:
                    comtypes.CoUninitialize()
                except Exception:
                    pass
