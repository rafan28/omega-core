"""
Desktop Search Service for Omega Core (backend, UI-agnostic).

Ported from the PyQt6 overlay's DesktopSearchEngine and upgraded:
  - real .lnk target resolution via comtypes (fixes icons + paths)
  - rapidfuzz fuzzy matching (prefix / substring / fuzzy tiers)
  - acronym + alias matching (vsc -> Visual Studio Code)
  - frequency + recency ranking via ActionHistory.usage_map
  - UWP app discovery via the Start Menu cache (Get-StartApps data)
"""

import os
import re
import sys
import time
import subprocess
import json
import threading

from rapidfuzz import fuzz
from jarvis.logger import setup_logger
from jarvis.paths import get_log_dir
from omega.history import ActionHistory

logger = setup_logger("omega.search")

# NOTE: comtypes / COM is imported lazily inside _resolve_lnk(). Importing
# it at module scope initializes COM in the loading thread and is known to
# hang interpreter shutdown under pytest.

# Cache directory for UWP/Start-Menu app list (refreshed periodically)
_CACHE_DIR = get_log_dir()
_START_APPS_CACHE = os.path.abspath(os.path.join(_CACHE_DIR, "start_apps_cache.json"))
_SEARCH_INDEX_CACHE = os.path.abspath(os.path.join(_CACHE_DIR, "search_index_cache.json"))
_CACHE_TTL = 3600 * 6  # 6 hours


def _create_wscript_shell():
    """Create a thread-local WScript.Shell COM object once for fast batch .lnk resolution."""
    try:
        import win32com.client
        return win32com.client.Dispatch("WScript.Shell")
    except Exception:
        try:
            import comtypes.client
            import comtypes.client.dynamic
            return comtypes.client.dynamic.Dispatch("WScript.Shell")
        except Exception:
            return None


def _resolve_lnk(path, shell=None):
    """Resolve a .lnk shortcut to its target path via COM / WScript.Shell (Windows only).
    COM is imported lazily and never during module import."""
    if not path or not path.lower().endswith(".lnk"):
        return None
    try:
        sh = shell or _create_wscript_shell()
        if sh is None:
            return None
        shortcut = sh.CreateShortcut(path)
        target = shortcut.TargetPath or ""
        icon = shortcut.IconLocation or ""
        return {"target": target, "icon": icon}
    except Exception:
        return None


class SearchService:
    """Indexes apps/files/commands/workspaces and answers ranked queries."""

    def __init__(self, api_url="http://127.0.0.1:8000", api_key="",
                 history=None):
        self.api_url = api_url
        self.api_key = api_key
        self.history = history or ActionHistory()
        self.items = []
        self.built_in_apps = []
        self.installed_apps = []
        self.system_commands = []
        self.recent_files = []
        self.workspace_items = []
        self.uwp_apps = []
        self.desktop_items = []
        self.user_dir_items = []
        self._search_cache = {}
        self._cache_lock = threading.Lock()
        self._init_builtins()
        self.installed_apps = list(self.built_in_apps)

        # Quick synchronous initial assembly (<25ms): load cached index + lightweight workspace list
        loaded_cache = self._load_index_cache()
        if not loaded_cache:
            try:
                if os.path.exists(_START_APPS_CACHE):
                    with open(_START_APPS_CACHE, "r", encoding="utf-8") as f:
                        self.uwp_apps = json.load(f)
            except Exception:
                pass
            try:
                self._scan_desktop()
            except Exception:
                pass

        try:
            self._fetch_workspaces()
        except Exception:
            pass

        self._assemble()

        # Background thread incrementally refreshes Desktop, Files, Start Menu, Recent & UWP
        self._t = threading.Thread(target=self.scan_all, daemon=True,
                                   name="omega-search-index")
        self._t.start()

    def _load_index_cache(self) -> bool:
        """Load cached Start Menu, UWP, recent, desktop, and user directory items for instant startup."""
        try:
            if not os.path.exists(_SEARCH_INDEX_CACHE):
                return False
            with open(_SEARCH_INDEX_CACHE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return False
            installed = data.get("installed_apps")
            if isinstance(installed, list) and installed:
                self.installed_apps = installed
            uwp = data.get("uwp_apps")
            if isinstance(uwp, list):
                self.uwp_apps = uwp
            recent = data.get("recent_files")
            if isinstance(recent, list):
                self.recent_files = recent
            desktop = data.get("desktop_items")
            if isinstance(desktop, list):
                self.desktop_items = desktop
            user_dirs = data.get("user_dir_items")
            if isinstance(user_dirs, list):
                self.user_dir_items = user_dirs
            return bool(installed or user_dirs)
        except Exception:
            return False

    def _save_index_cache(self):
        """Atomically persist search index snapshot to disk for instant next launch."""
        try:
            os.makedirs(_CACHE_DIR, exist_ok=True)
            payload = {
                "built_at": time.time(),
                "installed_apps": self.installed_apps,
                "uwp_apps": self.uwp_apps,
                "recent_files": self.recent_files,
                "desktop_items": self.desktop_items,
                "user_dir_items": self.user_dir_items,
            }
            tmp_path = f"{_SEARCH_INDEX_CACHE}.{threading.get_ident()}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            os.replace(tmp_path, _SEARCH_INDEX_CACHE)
        except Exception as e:
            logger.debug(f"Could not save search index cache: {e}")

    # ── Built-in catalog (curated, always present) ────────────────

    def _init_builtins(self):
        import shutil
        code_path = shutil.which("code") or os.path.expandvars(
            r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe")
        if code_path and code_path.lower().endswith((".cmd", ".bat")):
            cand = os.path.normpath(os.path.join(os.path.dirname(code_path), "..", "Code.exe"))
            if os.path.exists(cand):
                code_path = cand
            else:
                local_code = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe")
                if os.path.exists(local_code):
                    code_path = local_code

        wt_path = shutil.which("wt") or shutil.which("wt.exe") or os.path.expandvars(
            r"%LOCALAPPDATA%\Microsoft\WindowsApps\wt.exe")
        ps_path = shutil.which("powershell") or os.path.expandvars(
            r"%WINDIR%\System32\WindowsPowerShell\v1.0\powershell.exe")
        exp_path = os.path.expandvars(r"%WINDIR%\explorer.exe")
        np_path = shutil.which("notepad") or os.path.expandvars(r"%WINDIR%\notepad.exe")
        tm_path = shutil.which("taskmgr") or os.path.expandvars(r"%WINDIR%\system32\taskmgr.exe")
        calc_path = shutil.which("calc") or os.path.expandvars(r"%WINDIR%\system32\calc.exe")

        def _e(p):
            return p if p and os.path.exists(p) else ""

        from omega.computer.icons import get_icon_data_url

        self.built_in_apps = [
            {"id": "app_vscode", "title": "Visual Studio Code", "type": "app",
             "sub": "Application", "path": _e(code_path), "command": "code",
             "icon": get_icon_data_url(_e(code_path)) or "",
             "keywords": ["vscode", "vs code", "vsc", "code", "editor", "ide"]},
            {"id": "app_wt", "title": "Windows Terminal", "type": "app",
             "sub": "Application", "path": _e(wt_path), "command": "wt.exe",
             "icon": get_icon_data_url(_e(wt_path)) or "",
             "keywords": ["terminal", "wt", "console", "cmd", "shell"]},
            {"id": "app_ps", "title": "Windows PowerShell", "type": "app",
             "sub": "Application", "path": _e(ps_path), "command": "powershell.exe",
             "icon": get_icon_data_url(_e(ps_path)) or "",
             "keywords": ["powershell", "ps", "pwsh", "shell"]},
            {"id": "app_explorer", "title": "File Explorer", "type": "app",
             "sub": "Application", "path": _e(exp_path), "command": "explorer.exe",
             "icon": get_icon_data_url(_e(exp_path)) or "",
             "keywords": ["explorer", "files", "folder"]},
            {"id": "app_notepad", "title": "Notepad", "type": "app",
             "sub": "Application", "path": _e(np_path), "command": "notepad.exe",
             "icon": get_icon_data_url(_e(np_path)) or "",
             "keywords": ["notepad", "notes", "text", "editor"]},
            {"id": "app_taskmgr", "title": "Task Manager", "type": "app",
             "sub": "Application", "path": _e(tm_path), "command": "taskmgr.exe",
             "icon": get_icon_data_url(_e(tm_path)) or "",
             "keywords": ["task manager", "taskmgr", "processes", "cpu"]},
            {"id": "app_calc", "title": "Calculator", "type": "app",
             "sub": "Application", "path": _e(calc_path), "command": "calc.exe",
             "icon": get_icon_data_url(_e(calc_path)) or "",
             "keywords": ["calculator", "calc", "math"]},
        ]

        self.system_commands = [
            {"id": "cmd_settings", "title": "Open Settings", "type": "settings",
             "sub": "System Command", "command": "ms-settings:", "path": "",
             "keywords": ["settings", "control panel", "preferences"]},
            {"id": "cmd_autostart", "title": "Start Omega when I sign in to Windows", "type": "settings",
             "sub": "Startup Preference · Toggle automatic Windows login startup", "command": "__toggle_autostart__", "path": "",
             "keywords": ["startup", "autostart", "auto start", "boot", "sign in", "login", "windows startup", "settings"]},
            {"id": "cmd_sound", "title": "Sound Settings", "type": "settings",
             "sub": "System Command", "command": "ms-settings:sound", "path": "",
             "keywords": ["sound", "volume", "audio", "mute"]},
            {"id": "cmd_display", "title": "Display Settings", "type": "settings",
             "sub": "System Command", "command": "ms-settings:display", "path": "",
             "keywords": ["display", "monitor", "brightness"]},
            {"id": "cmd_network", "title": "Network Settings", "type": "settings",
             "sub": "System Command", "command": "ms-settings:network", "path": "",
             "keywords": ["network", "wifi", "internet"]},
            {"id": "cmd_bt", "title": "Bluetooth Settings", "type": "settings",
             "sub": "System Command", "command": "ms-settings:bluetooth", "path": "",
             "keywords": ["bluetooth", "pair", "device"]},
            {"id": "cmd_sysinfo", "title": "System Diagnostics", "type": "action",
             "sub": "Omega Command", "command": "system_info", "path": "",
             "keywords": ["diagnostics", "cpu", "ram", "performance"]},
            {"id": "cmd_lock", "title": "Lock Workstation", "type": "action",
             "sub": "Security", "command": "rundll32.exe user32.dll,LockWorkStation",
             "path": "", "keywords": ["lock", "lock workstation", "screen", "log off"]},
            {"id": "cmd_shutdown", "title": "Shutdown Computer", "type": "action",
             "sub": "System Power", "command": "shutdown", "path": "",
             "keywords": ["shutdown", "turn off", "power off", "shut down", "power"]},
            {"id": "cmd_restart", "title": "Restart Computer", "type": "action",
             "sub": "System Power", "command": "restart", "path": "",
             "keywords": ["restart", "reboot"]},
            {"id": "cmd_sleep", "title": "Sleep / Suspend", "type": "action",
             "sub": "System Power", "command": "sleep", "path": "",
             "keywords": ["sleep", "suspend", "standby"]},
        ]

        # Registered AI actions catalog for Universal Search
        self.ai_actions = [
            {
                "id": "ai_summarize_today",
                "title": "Summarize what I did today",
                "type": "ai",
                "sub": "AI Activity Summary",
                "command": "summarize what I did today",
                "keywords": ["summarize", "today", "activity", "work", "what did i do today", "summary of today", "daily summary", "recap"],
            },
            {
                "id": "ai_summarize_recent",
                "title": "Summarize my recent activity",
                "type": "ai",
                "sub": "AI Activity Summary",
                "command": "summarize my recent activity",
                "keywords": ["summarize", "recent", "activity", "work", "history", "recent activity", "apps", "timeline", "what was i doing"],
            },
            {
                "id": "ai_what_working_on",
                "title": "What was I working on yesterday?",
                "type": "ai",
                "sub": "AI Context Retrieval",
                "command": "what was I working on yesterday?",
                "keywords": ["what was i working on", "yesterday", "working", "context", "history", "what did i work on"],
            },
            {
                "id": "ai_explain_project",
                "title": "Explain what this project does",
                "type": "ai",
                "sub": "AI Project Analysis",
                "command": "explain what this project does",
                "keywords": ["explain", "project", "codebase", "overview", "what does this project do", "architecture"],
            },
            {
                "id": "ai_week_summary",
                "title": "Summarize my activity this week",
                "type": "ai",
                "sub": "AI Activity Summary",
                "command": "summarize my activity this week",
                "keywords": ["week", "summarize my week", "weekly", "activity this week", "what did i do this week"],
            },
            {
                "id": "ai_summarize_doc",
                "title": "Summarize this file",
                "type": "ai",
                "sub": "AI Document Analysis",
                "command": "summarize this file",
                "action": "summarize",
                "keywords": ["summarize", "summary", "document", "file", "pdf", "docx", "analyze", "overview", "recap"],
            },
            {
                "id": "ai_explain_doc",
                "title": "Explain this file",
                "type": "ai",
                "sub": "AI Document Analysis",
                "command": "explain this file",
                "action": "explain",
                "keywords": ["explain", "explanation", "document", "file", "pdf", "docx", "analyze", "breakdown", "understand", "paper"],
            },
        ]

    # ── Index build ───────────────────────────────────────────────

    def scan_all(self):
        """Full incremental index build prioritizing user files & Start Menu apps before slower UWP checks."""
        coinit = False
        try:
            import pythoncom
            pythoncom.CoInitialize()
            coinit = True
        except Exception:
            pass

        shell = _create_wscript_shell()
        try:
            # Stage B1: Fast Desktop + Documents/Downloads + Workspaces (~30ms)
            self._scan_desktop(shell=shell)
            self._scan_user_directories()
            self._fetch_workspaces()
            self._assemble()

            # Stage B2: Start Menu shortcuts + icons (~350ms)
            self._scan_start_menu(shell=shell)
            self._assemble()

            # Stage B3: Recent files + UWP Store apps + persist cache
            self._scan_recent_files(shell=shell)
            self._scan_uwp_apps()
            self._assemble()
            self._save_index_cache()
            logger.info(f"Search index built: {len(self.items)} items")
        finally:
            if coinit:
                try:
                    import pythoncom
                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    def _scan_start_menu(self, shell=None):
        start_dirs = [
            os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        ]
        apps = {}
        skip_words = ["uninstall", "help", "readme", "documentation",
                      "website", "manual", "license"]
        local_shell = shell or _create_wscript_shell()

        for s_dir in start_dirs:
            if not os.path.isdir(s_dir):
                continue
            for root, _, files in os.walk(s_dir):
                for f in files:
                    lf = f.lower()
                    if not lf.endswith(".lnk"):
                        continue
                    title = f[:-4]
                    tl = title.lower()
                    if any(w in tl for w in skip_words):
                        continue
                    full = os.path.join(root, f)
                    if title in apps:
                        continue

                    # Resolve the real target (fixes icons + dedup by target)
                    info = _resolve_lnk(full, shell=local_shell)
                    target = (info or {}).get("target", "")

                    from omega.computer.icons import get_icon_data_url
                    icon_data = get_icon_data_url(full) or (get_icon_data_url(target) if target else "") or ""

                    keywords = [tl, title.replace(" ", "")] + tl.split()
                    apps[title] = {
                        "id": f"app_{tl.replace(' ', '_')}",
                        "title": title, "type": "app", "sub": "Application",
                        "path": full, "target": target,
                        "icon": icon_data,
                        "command": full,
                        "keywords": keywords,
                    }

        # Merge built-ins
        for b in self.built_in_apps:
            existing = next((a for a in apps.values()
                             if os.path.normcase(a.get("target", "")) ==
                             os.path.normcase(b["path"]) and b["path"]), None)
            if existing:
                existing["keywords"] = sorted(set(
                    existing["keywords"] + b["keywords"]))
            else:
                apps.setdefault(b["title"], b)

        self.installed_apps = sorted(apps.values(), key=lambda x: x["title"])

    def _scan_uwp_apps(self):
        """UWP/Store apps via PowerShell Get-StartApps (cached to disk)."""
        try:
            if os.path.exists(_START_APPS_CACHE):
                age = time.time() - os.path.getmtime(_START_APPS_CACHE)
                if age < _CACHE_TTL:
                    with open(_START_APPS_CACHE) as f:
                        data = json.load(f)
                    self.uwp_apps = data
                    return
            run_kwargs = {
                "capture_output": True,
                "text": True,
                "timeout": 20,
            }
            if sys.platform == "win32":
                run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = subprocess.SW_HIDE
                run_kwargs["startupinfo"] = si
            out = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-WindowStyle",
                    "Hidden",
                    "-Command",
                    "Get-StartApps | ConvertTo-Json -Compress",
                ],
                **run_kwargs,
            )
            entries = json.loads(out.stdout) if out.stdout else []
            if isinstance(entries, dict):
                entries = [entries]
            from omega.computer.icons import get_icon_data_url
            self.uwp_apps = [
                {
                    "id": f"uwp_{e.get('AppID', '')[:24]}",
                    "title": e.get("Name", ""),
                    "type": "app", "sub": "App",
                    "path": "", "command": f"explorer.exe shell:appsFolder\\{e.get('AppID', '')}",
                    "target": f"shell:appsFolder\\{e.get('AppID', '')}",
                    "icon": get_icon_data_url(f"shell:appsFolder\\{e.get('AppID', '')}") or "",
                    "keywords": [e.get("Name", "").lower()],
                    "uwp": True,
                }
                for e in entries
                if e.get("Name") and "monitor" not in e.get("AppID", "").lower()
            ]
            with open(_START_APPS_CACHE, "w") as f:
                json.dump(self.uwp_apps, f)
        except Exception as e:
            logger.debug(f"UWP scan skipped: {e}")
            self.uwp_apps = []

    def _scan_recent_files(self, shell=None):
        recent = os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Recent")
        out = []
        local_shell = shell or _create_wscript_shell()
        if os.path.isdir(recent):
            try:
                for f in sorted(os.listdir(recent), key=lambda x: -os.path.getmtime(os.path.join(recent, x)))[:150]:
                    if not f.lower().endswith(".lnk"):
                        continue
                    name = f[:-4]
                    p = os.path.normpath(os.path.join(recent, f))
                    info = _resolve_lnk(p, shell=local_shell)
                    target = (info or {}).get("target", "")

                    # If target is resolved, verify it exists on disk. Skip stale shortcuts.
                    if target:
                        norm_target = os.path.normpath(target)
                        if not os.path.exists(norm_target):
                            continue
                        actual_path = norm_target
                    else:
                        actual_path = p

                    is_dir = os.path.isdir(actual_path)
                    out.append({
                        "id": f"file_{name}",
                        "title": name,
                        "type": "folder" if is_dir else "file",
                        "sub": "Folder" if is_dir else "Recent File",
                        "path": actual_path,
                        "target": actual_path,
                        "command": actual_path,
                        "icon": (info or {}).get("icon", ""),
                        "keywords": [name.lower()] + name.lower().split(),
                    })
            except Exception as e:
                logger.debug(f"Recent scan skipped: {e}")
        self.recent_files = out

    def _scan_desktop(self, shell=None):
        desktop = os.path.normpath(os.path.expanduser("~/Desktop"))
        out = []
        local_shell = shell or _create_wscript_shell()
        if os.path.isdir(desktop):
            try:
                for f in os.listdir(desktop):
                    if f.startswith(".") or f.lower() == "desktop.ini":
                        continue
                    p = os.path.normpath(os.path.join(desktop, f))
                    is_dir = os.path.isdir(p)
                    actual_path = p
                    if p.lower().endswith(".lnk"):
                        info = _resolve_lnk(p, shell=local_shell)
                        if info and info.get("target") and os.path.exists(info["target"]):
                            actual_path = os.path.normpath(info["target"])
                            is_dir = os.path.isdir(actual_path)

                    out.append({
                        "id": f"desk_{f}",
                        "title": f if not f.lower().endswith(".lnk") else f[:-4],
                        "type": "folder" if is_dir else "file",
                        "sub": "Folder" if is_dir else "File",
                        "path": actual_path,
                        "target": actual_path,
                        "command": actual_path,
                        "keywords": [f.lower()] + f.lower().split(),
                    })
            except Exception:
                pass
        self.desktop_items = out

    def _scan_user_directories(self):
        """Index user Documents, Downloads, and current workspace folders/files (when not inside install dir)."""
        dirs_to_scan = [
            os.path.normpath(os.path.expanduser("~/Documents")),
            os.path.normpath(os.path.expanduser("~/Downloads")),
        ]
        cwd = os.path.normpath(os.getcwd())
        cwd_lower = cwd.lower()
        if not (
            cwd_lower.endswith("\\resources\\backend")
            or "\\appdata\\local\\omega" in cwd_lower
            or "\\program files\\omega" in cwd_lower
        ):
            dirs_to_scan.append(cwd)
        skip_names = {
            "node_modules", ".git", "__pycache__", "target", "venv", ".venv",
            "dist", ".gemini", "desktop.ini", "$recycle.bin", "appdata",
        }
        out = []
        for base_d in dirs_to_scan:
            if not os.path.isdir(base_d):
                continue
            try:
                for root, dirs, files in os.walk(base_d):
                    dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in skip_names]
                    rel = os.path.relpath(root, base_d)
                    depth = 0 if rel == "." else len(rel.split(os.sep))
                    if depth > 2:
                        dirs[:] = []
                        continue

                    if depth <= 1:
                        for d in dirs:
                            dp = os.path.normpath(os.path.join(root, d))
                            out.append({
                                "id": f"usr_dir_{abs(hash(dp)) % 10000000}",
                                "title": d,
                                "type": "folder",
                                "sub": "Folder",
                                "path": dp,
                                "target": dp,
                                "command": dp,
                                "keywords": [d.lower()] + d.lower().replace("_", " ").replace("-", " ").split(),
                            })

                    for f in files:
                        if f.startswith(".") or f.lower() in skip_names:
                            continue
                        fp = os.path.normpath(os.path.join(root, f))
                        nl = f.lower()
                        out.append({
                            "id": f"usr_file_{abs(hash(fp)) % 10000000}",
                            "title": f,
                            "type": "file",
                            "sub": "Document",
                            "path": fp,
                            "target": fp,
                            "command": fp,
                            "keywords": [nl] + nl.replace("_", " ").replace("-", " ").split(),
                        })
            except Exception as e:
                logger.debug(f"Scan user directory skipped ({base_d}): {e}")
        self.user_dir_items = out

    def _fetch_workspaces(self):
        try:
            from jarvis.workspaces import WorkspaceManager
            data = WorkspaceManager(seed_defaults=False).list_workspaces()
        except Exception as e:
            logger.error(f"Failed to fetch workspaces from database: {e}")
            data = []

        self.workspace_items = [
            {
                "id": f"ws_{w.get('name')}",
                "title": f"{str(w.get('name', '')).capitalize()} Workspace",
                "type": "workspace",
                "sub": f"Workspace ({w.get('app_count', 0)} apps)" if w.get("app_count") else "Workspace",
                "path": "",
                "command": f"__restore__:{w.get('name', '')}",
                "target": w.get("name", ""),
                "keywords": [str(w.get("name", "")).lower(), "workspace"] + [a.lower() for a in (w.get("apps") or [])],
            }
            for w in data
        ]

    def _assemble(self):
        raw = (
            self.installed_apps + self.uwp_apps + self.system_commands
            + getattr(self, "ai_actions", [])
            + self.workspace_items + self.recent_files + self.desktop_items
            + self.user_dir_items
        )
        # Precompute normalized search metadata so scoring avoids repeated lower() and regex splits
        for it in raw:
            t = it.get("title", "")
            it["_title_lower"] = t.lower()
            it["_kws_lower"] = [k.lower() for k in it.get("keywords", [])]
            words = re.split(r"[-_. ]", t)
            it["_acronym"] = "".join(w[0] for w in words if w).lower()
        self.items = raw
        if hasattr(self, "_cache_lock") and hasattr(self, "_search_cache"):
            with self._cache_lock:
                self._search_cache.clear()

    # ── Query ─────────────────────────────────────────────────────

    def search(self, query, active_cat="all", limit=30):
        """Ranked search across the whole index with caching."""
        q = (query or "").strip().lower()
        cache_key = (q, active_cat, limit)
        if hasattr(self, "_cache_lock"):
            with self._cache_lock:
                cached = self._search_cache.get(cache_key)
                if cached:
                    cached_time, cached_res = cached
                    if time.time() - cached_time < 30.0:  # 30s TTL
                        return cached_res

        pool = self.items
        if active_cat != "all":
            tmap = {"app": ["app"], "settings": ["settings", "action"],
                    "workspace": ["workspace"], "file": ["file"],
                    "folder": ["folder"], "ai": ["ai"]}
            pool = [i for i in pool if i.get("type") in tmap.get(active_cat, [active_cat])]

        if not q:
            # No query: show recent searches + frequently used items + recent files
            recent_items = []
            try:
                recent_queries = self.history.get_recent_queries(limit=4)
                for rq in recent_queries:
                    recent_items.append({
                        "id": f"hist_{rq}",
                        "title": rq,
                        "type": "history",
                        "sub": "Recent Search",
                        "command": rq,
                        "keywords": [rq.lower()],
                    })
            except Exception:
                pass

            usage = self.history.usage_map()
            items = sorted(pool, key=lambda i: -usage.get(i["id"], 0))
            top = [i for i in items if usage.get(i["id"], 0) > 0]
            rest = [i for i in items if usage.get(i["id"], 0) == 0]
            return (recent_items + top + rest)[:limit]

        usage = self.history.usage_map()
        scored = []

        # Workspace save / snapshot intent
        save_m = re.match(r"^(?:save|snapshot|capture)(?:\s+(?:my|the|current))?\s+(?:desktop|workspace|state)(?:\s+as\s+(\w[\w\s-]*))?$", q) or \
                 re.match(r"^save(?:\s+current)?\s+(?:workspace|state)(?:\s+as)?\s+(\w[\w\s-]*)$", q)
        if save_m:
            raw_target = save_m.group(1)
            if raw_target and raw_target.strip() not in ("state", "desktop", "workspace", "current"):
                ws_name = raw_target.strip()
                scored.append((
                    220,
                    {
                        "id": f"ws_cmd_save_{ws_name}",
                        "title": f"Save Workspace as '{ws_name}'",
                        "type": "workspace",
                        "sub": "Workspace Command · Save current desktop state",
                        "command": f"__save_workspace__:{ws_name}",
                        "target": ws_name,
                        "path": "",
                        "keywords": [q, "workspace", "save", ws_name.lower()],
                    }
                ))
            else:
                scored.append((
                    220,
                    {
                        "id": "ws_cmd_capture_preview",
                        "title": "Save Desktop State · Name & Review Windows",
                        "type": "workspace",
                        "sub": "Workspace Command · Preview open applications and confirm name",
                        "command": "__capture_preview__",
                        "target": "capture_preview",
                        "path": "",
                        "keywords": [q, "workspace", "save state", "capture desktop"],
                    }
                ))

        # Manual workspace creation intent
        create_m = re.match(r"^(?:create|new|add)\s+(?:a\s+)?workspace$", q)
        if create_m:
            scored.append((
                270,
                {
                    "id": "ws_cmd_create",
                    "title": "Create Workspace · Open Workspace Editor",
                    "type": "workspace",
                    "sub": "Workspace Command · Search apps, configure args, and build profile",
                    "command": "__create_workspace__",
                    "target": "create_workspace",
                    "path": "",
                    "keywords": [q, "workspace", "create", "new"],
                }
            ))

        # Workspace list intent
        list_m = re.match(r"^(?:show|list|get|view)?\s*(?:all\s+|my\s+)?workspaces$", q)
        if list_m or q in ("workspaces", "my workspaces", "list workspaces", "list all workspaces"):
            scored.append((
                220,
                {
                    "id": "ws_cmd_list",
                    "title": "List All Saved Workspaces",
                    "type": "workspace",
                    "sub": "Workspace Command · View, edit, duplicate, and restore profiles",
                    "command": "__list_workspaces__",
                    "target": "all",
                    "path": "",
                    "keywords": [q, "workspace", "list"],
                }
            ))
            try:
                self._fetch_workspaces()
                for ws_item in self.workspace_items:
                    scored.append((195, ws_item))
            except Exception:
                pass

        # Workspace restore intent
        restore_m = re.match(r"^(?:restore|launch|open)(?:\s+(?:my|the))?(?:\s+workspace)?\s+(\w[\w\s-]*?)(?:\s+workspace)?$", q) or \
                    re.match(r"^(\w[\w\s-]*?)\s+workspace$", q)
        if restore_m:
            ws_name = restore_m.group(1).strip()
            if ws_name and ws_name.lower() not in ("workspace", "desktop", "all", "create", "new", "save", "delete", "list", "show", "get"):
                scored.append((
                    250,
                    {
                        "id": f"ws_cmd_restore_{ws_name}",
                        "title": f"Restore Workspace '{ws_name}'",
                        "type": "workspace",
                        "sub": "Workspace Command · Launch and reposition windows",
                        "command": f"__restore__:{ws_name}",
                        "target": ws_name,
                        "path": "",
                        "keywords": [q, "workspace", "restore", ws_name.lower()],
                    }
                ))

        # Check if query directly matches a workspace name (e.g. user typed "coding" or "study")
        try:
            for ws_item in self.workspace_items:
                ws_target = str(ws_item.get("target", "")).lower()
                ws_title = str(ws_item.get("title", "")).lower()
                if q == ws_target or q == ws_title or q == f"{ws_target} workspace" or q == f"workspace {ws_target}":
                    scored.append((250, ws_item))
        except Exception:
            pass

        # Workspace duplicate intent
        dup_m = re.match(r"^duplicate(?:\s+(?:my|the))?(?:\s+workspace)?\s+(\w[\w\s-]*?)(?:\s+workspace)?$", q)
        if dup_m:
            ws_name = dup_m.group(1).strip()
            if ws_name and ws_name not in ("workspace", "desktop", "all"):
                scored.append((
                    220,
                    {
                        "id": f"ws_cmd_dup_{ws_name}",
                        "title": f"Duplicate Workspace '{ws_name}'",
                        "type": "workspace",
                        "sub": "Workspace Command · Create a copy of this workspace",
                        "command": f"__duplicate_workspace__:{ws_name}:{ws_name}_copy",
                        "target": ws_name,
                        "path": "",
                        "keywords": [q, "workspace", "duplicate", ws_name.lower()],
                    }
                ))

        # Workspace delete intent
        delete_m = re.match(r"^delete(?:\s+(?:my|the))?(?:\s+workspace)?\s+(\w[\w\s-]*?)(?:\s+workspace)?$", q)
        if delete_m:
            ws_name = delete_m.group(1).strip()
            if ws_name and ws_name not in ("workspace", "desktop", "all"):
                scored.append((
                    220,
                    {
                        "id": f"ws_cmd_delete_{ws_name}",
                        "title": f"Delete Workspace '{ws_name}'",
                        "type": "workspace",
                        "sub": "Workspace Command · Remove workspace and snapshots",
                        "command": f"__delete_workspace__:{ws_name}",
                        "target": ws_name,
                        "path": "",
                        "keywords": [q, "workspace", "delete", ws_name.lower()],
                    }
                ))

        # Document analysis intent (e.g., "explain paper.pdf", "summarize report.docx", "explain this file")
        doc_intent_match = re.match(r"^(summarize|explain)\s+(?:this\s+)?(?:file|doc|document)?\s*(.*)$", q)
        if doc_intent_match:
            action_type = doc_intent_match.group(1).lower()
            target_file_query = doc_intent_match.group(2).strip()

            if not target_file_query or target_file_query in ("file", "document", "this file", "this document"):
                action_title = "Summarize this file" if action_type == "summarize" else "Explain this file"
                scored.append((
                    195,
                    {
                        "id": f"ai_{action_type}_doc_generic",
                        "title": action_title,
                        "type": "ai",
                        "sub": "AI Document Analysis · Choose or search for a file",
                        "command": f"{action_type} this file",
                        "action": action_type,
                        "path": "",
                        "target": "",
                        "keywords": [q, action_type, "document", "file"],
                    }
                ))
            else:
                # Find matching files in pool
                matching_files = [
                    item for item in pool
                    if item.get("type") in ("file", "folder") and (
                        target_file_query in item.get("_title_lower", "") or
                        target_file_query in item.get("path", "").lower()
                    )
                ]
                for mf in matching_files[:3]:
                    f_title = mf.get("title", "")
                    f_path = mf.get("path") or mf.get("target") or ""
                    verb = "Summarize" if action_type == "summarize" else "Explain"
                    scored.append((
                        190,
                        {
                            "id": f"ai_doc_{action_type}_{abs(hash(f_path)) % 100000}",
                            "title": f"{verb} {f_title}",
                            "type": "ai",
                            "sub": f"AI Document Analysis · {f_path}",
                            "command": f"{action_type} {f_path}",
                            "action": action_type,
                            "path": f_path,
                            "target": f_path,
                            "file_name": f_title,
                            "keywords": [q, action_type, f_title.lower()],
                        }
                    ))

        # Action intent prefixes (e.g., "open chrome", "launch vscode")
        action_target = None
        for pfx in ("open ", "launch ", "start ", "run "):
            if q.startswith(pfx):
                action_target = q[len(pfx):].strip()
                break

        # Question / AI intent (e.g. "what was I working on", "explain...", "summarize...")
        is_question = q.startswith((
            "what ", "why ", "how ", "when ", "where ", "tell me ",
            "explain ", "did i ", "was i ", "summarize", "show my ",
            "find what ", "who ",
        )) or "?" in q

        # Synthesize top AI action for direct questions
        if is_question and len(q) >= 5:
            scored.append((
                125,
                {
                    "id": f"ai_ask_{abs(hash(q)) % 100000}",
                    "title": f"Ask Omega: \"{query.strip()}\"",
                    "type": "ai",
                    "sub": "AI Question & Context Analysis",
                    "command": query.strip(),
                    "keywords": [q],
                }
            ))

        # Check if query matches any previous search in history (modest score so real files and apps outrank history)
        try:
            for rq in self.history.get_recent_queries(limit=10):
                if q in rq.lower():
                    scored.append((
                        45,
                        {
                            "id": f"hist_{rq}",
                            "title": rq,
                            "type": "history",
                            "sub": "Recent Search",
                            "command": rq,
                            "keywords": [rq.lower()],
                        },
                    ))
        except Exception:
            pass

        for item in pool:
            s = self._score_item(item, q)
            # If user typed an action prefix ("open <target>"), also evaluate target
            if action_target:
                s_action = self._score_item(item, action_target)
                if s_action > 0 and item.get("type") in ("app", "folder", "file"):
                    s = max(s, s_action + 30)

            if s > 0:
                # Frequency boost: +2 per usage, capped
                s += min(usage.get(item["id"], 0) * 2, 20)
                scored.append((s, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        # Deduplicate results by ID
        seen = set()
        results = []
        from omega.computer.icons import get_icon_data_url
        for _, item in scored:
            if item["id"] not in seen:
                seen.add(item["id"])
                # Ensure app items have real icon data URL populated
                if item.get("type") == "app" and not item.get("icon"):
                    p = item.get("path") or item.get("target") or item.get("command")
                    if p:
                        item["icon"] = get_icon_data_url(p) or ""
                results.append(item)
            if len(results) >= limit:
                break

        if hasattr(self, "_cache_lock"):
            with self._cache_lock:
                if len(self._search_cache) > 200:
                    self._search_cache.clear()
                self._search_cache[cache_key] = (time.time(), results)

        return results

    def _score_item(self, item, q):
        """Tiered scoring: exact > prefix > acronym > word > substring > fuzzy."""
        title = item.get("_title_lower")
        if title is None:
            title = item["title"].lower()
            item["_title_lower"] = title
            item["_kws_lower"] = [k.lower() for k in item.get("keywords", [])]
            words = re.split(r"[-_. ]", item["title"])
            item["_acronym"] = "".join(w[0] for w in words if w).lower()

        kws = item.get("_kws_lower", [])

        if title == q:
            return 130
        if title.startswith(q):
            return 100
        # acronym (vsc -> Visual Studio Code)
        if item.get("_acronym") == q:
            return 95
        if any(k == q for k in kws):
            return 90
        if any(k.startswith(q) for k in kws):
            return 80
        if f" {q}" in title or f"_{q}" in title or f"-{q}" in title:
            return 75
        if q in title:
            return 60
        if any(q in k for k in kws):
            return 45
        # fuzzy fallback (catches typos like 'firefix')
        if len(q) >= 3:
            if fuzz.ratio(q, title) >= 75 or \
               any(len(k) >= max(3, len(q) - 2) and fuzz.ratio(q, k) >= 78 for k in kws):
                return 30
        return 0

    def record_launch(self, item_id, title):
        """Bump usage when a result is opened (feeds frequency ranking)."""
        self.history.record_usage(item_id, title)
        if hasattr(self, "_cache_lock"):
            with self._cache_lock:
                self._search_cache.clear()
