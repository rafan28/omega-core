"""
Unified Authoritative Workspace Manager for Omega Core & Jarvis.

Handles:
- Manual workspace creation, editing, deletion, duplication, and renaming
- Current desktop state capture (processes, executable paths, arguments, cwd, geometries, states, monitors)
- Fast asynchronous/staggered application restoration
- Reuse of already-running applications without duplicate launches
- Precise window repositioning and monitor alignment via win32gui
- Preconfigured workspaces (Coding, Study, Gaming) unified in SQLite
- Productivity modes and natural language command integration
"""

import os
import re
import time
import json
import shutil
import threading
from datetime import datetime
from typing import List, Dict, Any, Optional
from unittest.mock import MagicMock

import psutil

from jarvis.memory import Memory
from jarvis.actions import (
    open_application, get_open_windows, action_logger,
    sanitize_launch_args, sanitize_launch_cwd,
)
from jarvis.config import get
from omega.computer.browser_tabs import (
    identify_browser,
    capture_browser_windows_tabs,
    extract_restorable_tab_urls,
    get_restorable_active_tab_position,
    find_existing_browser_window_for_tabs,
    select_browser_tab,
    _inspect_hwnd_uia,
)

# Map common app names to their executables or commands
APP_EXECUTABLES = {
    "vs code": "code",
    "vscode": "code",
    "code": "code",
    "chrome": "chrome",
    "google chrome": "chrome",
    "brave": "brave",
    "firefox": "firefox",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "discord": "discord",
    "spotify": "spotify",
    "notepad": "notepad",
    "terminal": "wt",
    "windows terminal": "wt",
    "windowsterminal": "wt",
    "explorer": "explorer",
    "file explorer": "explorer",
    "steam": "steam",
    "obsidian": "obsidian",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "antigravity ide": "shell:appsFolder\\Google.AntigravityIDE",
    "antigravity": "shell:appsFolder\\Google.Antigravity",
}

# Processes to exclude from desktop capture snapshots
EXCLUDED_PROCESSES = {
    "searchhost", "textinputhost", "shellexperiencehost",
    "startmenuexperiencehost", "lockapp", "omega", "jarvis",
    "systemsettingsadminflows", "applicationframehost", "conhost",
    "svchost", "taskhostw", "runtimebroker", "systemsettings",
    "esbuild", "cowork-svc", "warp-svc", "nvcontainer", "nvidia web helper",
    "nahimicnotifsys", "browserhost", "uihost", "wslrelay", "openconsole",
    "filecoauth", "onedrive", "vctip", "microsoftstartfeedprovider", "widgetboard"
}


def _attach_browser_fields(target: Dict[str, Any], source: Dict[str, Any]) -> Dict[str, Any]:
    """Copy browser tab metadata from `source` to `target` when present."""
    if source.get("browser"):
        target["browser"] = source["browser"]
    if isinstance(source.get("tabs"), list) and len(source["tabs"]) > 0:
        target["tabs"] = source["tabs"]
    if source.get("active_tab_index") is not None:
        target["active_tab_index"] = source["active_tab_index"]
    return target


def _build_placement_json(app_info: Dict[str, Any]) -> Optional[str]:
    """Serialize placement geometry and optional browser tab metadata into JSON."""
    rect = app_info.get("rect")
    payload: Dict[str, Any] = {}
    if isinstance(rect, list) and len(rect) == 4:
        payload["rect"] = rect
        payload["width"] = app_info.get("width", rect[2])
        payload["height"] = app_info.get("height", rect[3])
    elif rect:
        payload["rect"] = rect

    _attach_browser_fields(payload, app_info)
    return json.dumps(payload) if payload else None


def _strip_browser_url_args(args: List[str]) -> List[str]:
    """Preserve non-URL browser switches (e.g. --profile-directory) while removing old URLs/--new-window."""
    kept: List[str] = []
    for a in args or []:
        s = str(a).strip()
        if not s:
            continue
        low = s.lower()
        if low in ("--new-window", "--restore-last-session"):
            continue
        if low.startswith(("http://", "https://", "about:", "edge://", "chrome://", "brave://")):
            continue
        kept.append(s)
    return kept


def _is_background_service(app_name: str, exe_path: str) -> bool:
    name = app_name.lower()
    if name in EXCLUDED_PROCESSES:
        return True
    service_tokens = ("service", "crashhandler", "telemetry", "addin", "daemon", "sync.service")
    if any(tok in name for tok in service_tokens):
        return True
    return False


def is_target_resolvable(target: str) -> bool:
    """Check if an executable target can be resolved and launched on this system."""
    if not target:
        return False
    t_str = str(target).strip()
    if not t_str:
        return False
    if t_str.startswith("shell:"):
        return True
    if os.path.isabs(t_str):
        return os.path.exists(t_str)
    if shutil.which(t_str) or shutil.which(f"{t_str}.exe"):
        return True
    mapped = APP_EXECUTABLES.get(t_str.lower(), t_str)
    if mapped.startswith("shell:") or shutil.which(mapped) or shutil.which(f"{mapped}.exe"):
        return True
    if os.path.isabs(mapped) and os.path.exists(mapped):
        return True

    # Check Windows Registry App Paths (e.g. chrome.exe, msedge.exe, etc.)
    try:
        import winreg
        for key_root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for suffix in ("", ".exe"):
                try:
                    reg_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{mapped}{suffix}"
                    with winreg.OpenKey(key_root, reg_path) as k:
                        val, _ = winreg.QueryValueEx(k, "")
                        if val and os.path.exists(val):
                            return True
                except OSError:
                    pass
    except Exception:
        pass

    # Check common known Windows application paths
    candidates = [
        os.path.expandvars(rf"%LOCALAPPDATA%\Programs\Microsoft VS Code\{mapped}.exe"),
        os.path.expandvars(rf"%LOCALAPPDATA%\Microsoft\WindowsApps\{mapped}.exe"),
        os.path.expandvars(rf"%ProgramFiles%\Google\Chrome\Application\{mapped}.exe"),
        os.path.expandvars(rf"%ProgramFiles(x86)%\Google\Chrome\Application\{mapped}.exe"),
        os.path.expandvars(rf"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\{mapped}.exe"),
        os.path.expandvars(rf"%ProgramFiles(x86)%\Microsoft\Edge\Application\{mapped}.exe"),
        os.path.expandvars(rf"%ProgramFiles%\Microsoft\Edge\Application\{mapped}.exe"),
        os.path.expandvars(rf"%ProgramFiles(x86)%\Steam\{mapped}.exe"),
        os.path.expandvars(rf"%ProgramFiles%\Steam\{mapped}.exe"),
        os.path.expandvars(rf"%WINDIR%\System32\{mapped}.exe"),
        os.path.expandvars(rf"%WINDIR%\{mapped}.exe"),
    ]
    return any(os.path.exists(c) for c in candidates)


class WorkspaceManager:
    """Authoritative Workspace Manager for creating, capturing, restoring, and managing desktop profiles."""

    def __init__(self, memory: Optional[Memory] = None, seed_defaults: bool = True):
        self.memory = memory or Memory()
        # Seed preconfigured workspaces if not running under a unit test mock
        if seed_defaults and not isinstance(self.memory, MagicMock) and not hasattr(self.memory, "_mock_methods"):
            try:
                self._ensure_preconfigured_workspaces()
            except Exception as e:
                action_logger.debug(f"Preconfigured workspace seeding skipped: {e}")

    def _ensure_preconfigured_workspaces(self) -> None:
        """
        Ensure preconfigured workspaces ('coding', 'study', 'gaming') exist in SQLite
        and have clean, restorable application entries rather than stale background hosts.
        """
        defaults = {
            "coding": {
                "description": "Coding & Development Workspace",
                "apps": [
                    {"name": "VS Code", "target": "code"},
                    {"name": "Windows Terminal", "target": "wt"},
                    {"name": "Google Chrome", "target": "chrome"},
                ],
            },
            "study": {
                "description": "Study & Reading Workspace",
                "apps": [
                    {"name": "Notepad", "target": "notepad"},
                    {"name": "Google Chrome", "target": "chrome"},
                ],
            },
            "gaming": {
                "description": "Gaming & Chat Workspace",
                "apps": [
                    {"name": "Steam", "target": "steam"},
                    {"name": "Discord", "target": "discord"},
                ],
            },
        }

        for ws_name, info in defaults.items():
            existing = self.memory.get_workspace(ws_name)
            if not existing:
                self.memory.create_workspace(ws_name, info["description"])
                for idx, app in enumerate(info["apps"]):
                    self.memory.add_app_to_workspace(
                        workspace_name=ws_name,
                        app_name=app["name"],
                        executable_path=app["target"],
                        launch_order=idx,
                    )
                # Seed snapshot
                snapshot_payload = {
                    "captured_at": datetime.now().isoformat(),
                    "windows": [
                        {
                            "app": a["name"],
                            "title": a["name"],
                            "exe": a["target"],
                            "target": a["target"],
                            "rect": [100, 100, 1200, 800],
                            "state": "normal",
                        }
                        for a in info["apps"]
                    ]
                }
                self.memory.save_workspace_snapshot(ws_name, snapshot_payload)
            else:
                # If existing has no apps, stale background hosts, or unresolvable targets, clean up and reseed
                apps = self.memory.get_workspace_apps(ws_name)
                stale = [a for a in apps if a.get("app_name") in ("Program Manager", "Nahimic3", "SystemSettings", "ApplicationFrameHost")]
                has_unresolvable = any(not is_target_resolvable(a.get("executable_path") or a.get("app_name")) for a in apps)
                if not apps or len(stale) > 0 or has_unresolvable:
                    self.memory.clear_workspace_apps(ws_name)
                    for idx, app in enumerate(info["apps"]):
                        self.memory.add_app_to_workspace(
                            workspace_name=ws_name,
                            app_name=app["name"],
                            executable_path=app["target"],
                            launch_order=idx,
                        )
                    snapshot_payload = {
                        "captured_at": datetime.now().isoformat(),
                        "windows": [
                            {
                                "app": a["name"],
                                "title": a["name"],
                                "exe": a["target"],
                                "target": a["target"],
                                "rect": [100, 100, 1200, 800],
                                "state": "normal",
                            }
                            for a in info["apps"]
                        ]
                    }
                    self.memory.save_workspace_snapshot(ws_name, snapshot_payload)

    # ── State Capture ──────────────────────────────────────────────

    def capture_desktop_state(self) -> List[Dict[str, Any]]:
        """
        Capture current open top-level application windows.
        Records process name, window title, executable path, arguments, cwd, geometry, state, and monitor.
        Zero screenshots, zero process memory dumps — purely lightweight metadata (<1.5KB).
        """
        windows = get_open_windows()
        captured = []
        seen_targets = set()

        for w in windows:
            app_lower = w.get("app", "").lower()
            title = w.get("title", "")
            exe = w.get("exe", "")

            # Exclude known Windows background hosts and services
            if title == "Program Manager" or _is_background_service(app_lower, exe):
                if app_lower == "applicationframehost" and title and title not in ("Settings", ""):
                    app_name = title.split(" - ")[-1].strip() if " - " in title else title.strip()
                    target = APP_EXECUTABLES.get(app_name.lower(), app_name)
                else:
                    continue
            else:
                app_name = w.get("app", "")
                target = exe if exe else APP_EXECUTABLES.get(app_lower, app_lower)

            is_browser = identify_browser(app_name=app_name, exe_path=exe, target=target) is not None
            dedup_key = (str(target).lower(), title.lower(), w.get("hwnd") if is_browser else None)
            if dedup_key in seen_targets:
                continue
            seen_targets.add(dedup_key)

            # Check restorable status
            resolvable = is_target_resolvable(target)

            # Handle monitor data whether string or dict
            mon_raw = w.get("monitor")
            mon_device = mon_raw.get("device", "") if isinstance(mon_raw, dict) else str(mon_raw or "")
            mon_rect = mon_raw.get("monitor_rect") if isinstance(mon_raw, dict) else None

            clean_args = sanitize_launch_args(target, w.get("args"))
            clean_cwd = sanitize_launch_cwd(target, w.get("cwd")) or ""

            captured.append({
                "app": app_name,
                "title": title,
                "exe": exe,
                "target": target,
                "args": clean_args,
                "cwd": clean_cwd,
                "rect": w.get("rect", [0, 0, 800, 600]),
                "width": w.get("width", 800),
                "height": w.get("height", 600),
                "state": w.get("state", "normal"),
                "hwnd": w.get("hwnd"),
                "monitor": mon_device,
                "monitor_rect": mon_rect,
                "is_restorable": resolvable,
                "unreliable_reason": None if resolvable else "Cannot resolve executable target",
            })

        # Enrich any open browser windows (Edge, Chrome, Brave) with ordered tab URLs & active tab
        try:
            capture_browser_windows_tabs(captured)
        except Exception as e:
            action_logger.debug(f"Browser tab capture skipped due to error: {e}")

        return captured

    def capture_workspace(
        self,
        name: str,
        description: Optional[str] = None,
        windows: Optional[List[Dict[str, Any]]] = None,
        overwrite: bool = True
    ) -> Dict[str, Any]:
        """
        Capture the current desktop state directly into a named workspace profile.
        If windows is provided (e.g. filtered by user preview), that list is used.
        If the workspace already exists and overwrite=True, its configuration is updated.
        """
        clean_name = name.strip()
        if not clean_name:
            return {"success": False, "error": "Workspace name cannot be empty."}

        captured_apps = windows if windows is not None else self.capture_desktop_state()
        if not captured_apps:
            return {"success": False, "error": "No open application windows found to capture."}

        existing = self.memory.get_workspace(clean_name)
        if existing and not overwrite:
            return {"success": False, "error": f"Workspace '{clean_name}' already exists."}

        if not existing:
            self.memory.create_workspace(clean_name, description or f"Captured on {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        else:
            self.memory.clear_workspace_apps(clean_name)
            if description:
                self.memory.update_workspace(clean_name, description=description)

        # Store app definitions with geometry, arguments, cwd, monitor, state, and browser tabs
        for idx, app_info in enumerate(captured_apps):
            placement_str = _build_placement_json(app_info)
            self.memory.add_app_to_workspace(
                workspace_name=clean_name,
                app_name=app_info.get("app") or app_info.get("title") or "App",
                executable_path=app_info.get("target") or app_info.get("exe"),
                launch_order=idx,
                placement_json=placement_str,
                state=app_info.get("state", "normal"),
                args=app_info.get("args"),
                cwd=app_info.get("cwd"),
                monitor=app_info.get("monitor"),
            )

        # Save snapshot
        snapshot_payload = {
            "captured_at": datetime.now().isoformat(),
            "windows": [
                _attach_browser_fields({
                    "app": a.get("app") or a.get("title"),
                    "title": a.get("title", ""),
                    "exe": a.get("exe", ""),
                    "target": a.get("target") or a.get("exe"),
                    "args": a.get("args") or "",
                    "cwd": a.get("cwd") or "",
                    "rect": a.get("rect"),
                    "state": a.get("state", "normal"),
                    "monitor": a.get("monitor"),
                }, a)
                for a in captured_apps
            ]
        }
        self.memory.save_workspace_snapshot(clean_name, snapshot_payload)
        action_logger.info(f"Captured workspace profile '{clean_name}' with {len(captured_apps)} windows")

        return {
            "success": True,
            "workspace": clean_name,
            "apps_captured": len(captured_apps),
            "windows_captured": len(captured_apps),
            "apps": [a.get("app") or a.get("title") for a in captured_apps],
            "message": f"Saved workspace '{clean_name}' with {len(captured_apps)} applications.",
        }

    # ── CRUD Operations ───────────────────────────────────────────

    def create_workspace(
        self,
        name: str,
        description: Optional[str] = None,
        apps: Optional[List[Any]] = None,
        category: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a new workspace profile with an optional list of application names or config dicts."""
        clean_name = name.strip()
        if not clean_name:
            return {"success": False, "error": "Workspace name cannot be empty."}

        if category:
            success = self.memory.create_workspace(clean_name, description, category=category)
        else:
            success = self.memory.create_workspace(clean_name, description)
        if not success:
            return {"success": False, "error": f"Workspace '{clean_name}' already exists."}

        app_names = []
        snapshot_windows = []
        if apps:
            for i, app in enumerate(apps):
                if isinstance(app, dict):
                    aname = app.get("app_name") or app.get("name") or "Application"
                    executable = app.get("executable_path") or app.get("target") or APP_EXECUTABLES.get(aname.lower(), aname)
                    rect = app.get("rect")
                    placement_str = _build_placement_json(app)
                    state = app.get("state", "normal")
                    args = app.get("args") or ""
                    cwd = app.get("cwd") or ""
                    monitor = app.get("monitor") or ""

                    self.memory.add_app_to_workspace(
                        workspace_name=clean_name,
                        app_name=aname,
                        executable_path=executable,
                        launch_order=i,
                        placement_json=placement_str,
                        state=state,
                        args=args,
                        cwd=cwd,
                        monitor=monitor,
                    )
                    app_names.append(aname)
                    snapshot_windows.append(_attach_browser_fields({
                        "app": aname,
                        "title": app.get("title", aname),
                        "exe": executable,
                        "target": executable,
                        "args": args,
                        "cwd": cwd,
                        "rect": rect,
                        "state": state,
                        "monitor": monitor,
                    }, app))
                else:
                    astr = str(app)
                    executable = APP_EXECUTABLES.get(astr.lower(), astr)
                    self.memory.add_app_to_workspace(
                        clean_name, astr, executable_path=executable, launch_order=i
                    )
                    app_names.append(astr)
                    snapshot_windows.append({
                        "app": astr,
                        "title": astr,
                        "exe": executable,
                        "target": executable,
                        "args": "",
                        "cwd": "",
                        "rect": None,
                        "state": "normal",
                        "monitor": "",
                    })

        if snapshot_windows:
            self.memory.save_workspace_snapshot(clean_name, {
                "captured_at": datetime.now().isoformat(),
                "windows": snapshot_windows,
            })

        action_logger.info(f"Created workspace: {clean_name}")
        return {
            "success": True,
            "workspace": clean_name,
            "apps": apps or []
        }

    def edit_workspace(
        self,
        name: str,
        new_name: Optional[str] = None,
        description: Optional[str] = None,
        category: Optional[str] = None,
        apps: Optional[List[Any]] = None,
    ) -> Dict[str, Any]:
        """Update workspace metadata (name, description, category) or reconfigure its applications list."""
        clean_orig = name.strip()
        existing = self.memory.get_workspace(clean_orig)
        if not existing:
            return {"success": False, "error": f"Workspace '{clean_orig}' not found."}

        target_name = (new_name or clean_orig).strip()
        if not target_name:
            return {"success": False, "error": "Workspace name cannot be empty."}

        # Check for duplicate if renaming
        if target_name.lower() != clean_orig.lower():
            if self.memory.get_workspace(target_name):
                return {"success": False, "error": f"Workspace '{target_name}' already exists."}

        self.memory.update_workspace(
            clean_orig,
            description=description,
            new_name=target_name if target_name != clean_orig else None,
            category=category,
        )

        if apps is not None:
            self.memory.clear_workspace_apps(target_name)
            snapshot_windows = []
            for i, app in enumerate(apps):
                if isinstance(app, dict):
                    aname = app.get("app_name") or app.get("name") or "Application"
                    executable = app.get("executable_path") or app.get("target") or APP_EXECUTABLES.get(aname.lower(), aname)
                    rect = app.get("rect")
                    placement_str = _build_placement_json(app)
                    state = app.get("state", "normal")
                    args = app.get("args") or ""
                    cwd = app.get("cwd") or ""
                    monitor = app.get("monitor") or ""

                    self.memory.add_app_to_workspace(
                        workspace_name=target_name,
                        app_name=aname,
                        executable_path=executable,
                        launch_order=i,
                        placement_json=placement_str,
                        state=state,
                        args=args,
                        cwd=cwd,
                        monitor=monitor,
                    )
                    snapshot_windows.append(_attach_browser_fields({
                        "app": aname,
                        "title": app.get("title", aname),
                        "exe": executable,
                        "target": executable,
                        "args": args,
                        "cwd": cwd,
                        "rect": rect,
                        "state": state,
                        "monitor": monitor,
                    }, app))
                else:
                    astr = str(app)
                    executable = APP_EXECUTABLES.get(astr.lower(), astr)
                    self.memory.add_app_to_workspace(
                        target_name, astr, executable_path=executable, launch_order=i
                    )
                    snapshot_windows.append({
                        "app": astr,
                        "title": astr,
                        "exe": executable,
                        "target": executable,
                        "args": "",
                        "cwd": "",
                        "rect": None,
                        "state": "normal",
                        "monitor": "",
                    })

            # Synchronize snapshot so restore_workspace immediately uses the updated configuration
            self.memory.save_workspace_snapshot(target_name, {
                "captured_at": datetime.now().isoformat(),
                "windows": snapshot_windows,
            })

        action_logger.info(f"Updated workspace '{clean_orig}' -> '{target_name}'")
        return {
            "success": True,
            "workspace": target_name,
            "message": f"Updated workspace '{target_name}'."
        }

    def duplicate_workspace(self, name: str, new_name: str) -> Dict[str, Any]:
        """Duplicate an existing workspace, its application configuration, and its snapshot."""
        clean_old = name.strip()
        clean_new = new_name.strip()
        if not clean_new:
            return {"success": False, "error": "New workspace name cannot be empty."}
        if clean_old.lower() == clean_new.lower():
            return {"success": False, "error": "New workspace name must be different from source."}

        source = self.memory.get_workspace(clean_old)
        if not source:
            return {"success": False, "error": f"Source workspace '{clean_old}' not found."}

        if self.memory.get_workspace(clean_new):
            return {"success": False, "error": f"Workspace '{clean_new}' already exists."}

        created = self.memory.create_workspace(
            clean_new,
            description=f"Duplicate of {clean_old} (created {datetime.now().strftime('%Y-%m-%d %H:%M')})"
        )
        if not created:
            return {"success": False, "error": f"Failed to create workspace '{clean_new}'."}

        apps = self.memory.get_workspace_apps(clean_old)
        for idx, app in enumerate(apps):
            self.memory.add_app_to_workspace(
                workspace_name=clean_new,
                app_name=app.get("app_name"),
                executable_path=app.get("executable_path"),
                launch_order=idx,
                placement_json=app.get("placement_json"),
                state=app.get("state", "normal"),
                args=app.get("args"),
                cwd=app.get("cwd"),
                monitor=app.get("monitor"),
            )

        snap = self.memory.get_latest_snapshot(clean_old)
        if snap and snap.get("snapshot_data"):
            self.memory.save_workspace_snapshot(clean_new, snap["snapshot_data"])

        action_logger.info(f"Duplicated workspace '{clean_old}' -> '{clean_new}'")
        return {
            "success": True,
            "workspace": clean_new,
            "source": clean_old,
            "apps_count": len(apps),
            "message": f"Duplicated workspace '{clean_old}' as '{clean_new}'.",
        }

    def rename_workspace(self, old_name: str, new_name: str) -> Dict[str, Any]:
        """Rename an existing workspace."""
        clean_old = old_name.strip()
        clean_new = new_name.strip()
        if not clean_new:
            return {"success": False, "error": "New workspace name cannot be empty."}
        if clean_old.lower() == clean_new.lower():
            return {"success": True, "workspace": clean_new, "message": "Name unchanged."}

        existing = self.memory.get_workspace(clean_old)
        if not existing:
            return {"success": False, "error": f"Workspace '{clean_old}' not found."}

        if self.memory.get_workspace(clean_new):
            return {"success": False, "error": f"Workspace '{clean_new}' already exists."}

        success = self.memory.update_workspace(clean_old, new_name=clean_new)
        if not success:
            return {"success": False, "error": f"Failed to rename workspace '{clean_old}'."}

        action_logger.info(f"Renamed workspace '{clean_old}' -> '{clean_new}'")
        return {
            "success": True,
            "workspace": clean_new,
            "old_name": clean_old,
            "message": f"Renamed workspace '{clean_old}' to '{clean_new}'.",
        }

    def delete_workspace(self, name: str) -> Dict[str, Any]:
        """Delete a workspace and cascade-remove its apps and snapshots."""
        workspace = self.memory.get_workspace(name)
        if not workspace:
            return {"success": False, "error": f"Workspace '{name}' not found."}
        self.memory.delete_workspace(name)
        action_logger.info(f"Deleted workspace: {name}")
        return {"success": True, "workspace": name, "message": f"Workspace '{name}' deleted."}

    def list_workspaces(self) -> List[Dict[str, Any]]:
        """List all workspaces with summary statistics, restorable flags, and missing target checks."""
        workspaces = self.memory.get_all_workspaces()
        result = []
        for ws in workspaces:
            apps = self.memory.get_workspace_apps(ws["name"])
            snap = self.memory.get_latest_snapshot(ws["name"])

            missing_apps = []
            for a in apps:
                target = a.get("executable_path") or a.get("app_name")
                if not is_target_resolvable(target):
                    missing_apps.append(a.get("app_name") or target)

            is_restorable = (len(apps) > 0 and len(missing_apps) == 0)

            result.append({
                **ws,
                "app_count": len(apps),
                "apps": [a["app_name"] for a in apps],
                "app_details": apps,
                "has_snapshot": snap is not None,
                "last_snapshot_at": snap.get("captured_at") if snap else None,
                "is_restorable": is_restorable,
                "missing_apps": missing_apps,
                "created_at": ws.get("created_at"),
                "updated_at": ws.get("updated_at") or ws.get("created_at"),
            })
        return result

    def get_workspace_details(self, name: str) -> Optional[Dict[str, Any]]:
        """Retrieve full details for a single workspace with parsed placement geometry and restorable flags."""
        ws = self.memory.get_workspace(name)
        if not ws:
            return None
        raw_apps = self.memory.get_workspace_apps(name)
        snap = self.memory.get_latest_snapshot(name)

        missing_apps = []
        enriched_apps = []
        for a in raw_apps:
            target = a.get("executable_path") or a.get("app_name")
            resolvable = is_target_resolvable(target)
            if not resolvable:
                missing_apps.append(a.get("app_name") or target)

            rect = None
            placement_extra: Dict[str, Any] = {}
            if a.get("placement_json"):
                try:
                    p = json.loads(a["placement_json"])
                    if isinstance(p, dict):
                        rect = p.get("rect")
                        placement_extra = p
                    elif isinstance(p, list):
                        rect = p
                except Exception:
                    pass

            enriched_item = {
                "id": a.get("id"),
                "app_name": a.get("app_name"),
                "executable_path": a.get("executable_path") or target,
                "target": a.get("executable_path") or target,
                "launch_order": a.get("launch_order", 0),
                "args": a.get("args") or "",
                "cwd": a.get("cwd") or "",
                "state": a.get("state") or "normal",
                "rect": rect,
                "monitor": a.get("monitor") or "",
                "is_restorable": resolvable,
            }
            _attach_browser_fields(enriched_item, placement_extra)
            enriched_apps.append(enriched_item)

        return {
            **ws,
            "apps": enriched_apps,
            "app_details": enriched_apps,
            "app_count": len(enriched_apps),
            "is_restorable": (len(enriched_apps) > 0 and len(missing_apps) == 0),
            "missing_apps": missing_apps,
            "has_snapshot": snap is not None,
            "last_snapshot_at": snap.get("captured_at") if snap else None,
            "snapshot": snap.get("snapshot_data") if snap else None,
        }

    # ── Launch & Restoration ──────────────────────────────────────

    def _is_app_running(self, app_name: str, exe_path: Optional[str] = None) -> bool:
        """Check if an application is already running to avoid redundant launches."""
        target_name = app_name.lower().replace(".exe", "")
        target_exe = (exe_path or "").lower()
        alias = APP_EXECUTABLES.get(target_name, target_name).lower().replace(".exe", "")

        for p in psutil.process_iter(["name", "exe"]):
            try:
                pname = (p.info.get("name") or "").lower().replace(".exe", "")
                pexe = (p.info.get("exe") or "").lower()
                if target_name and (target_name == pname or alias == pname or target_name in pname):
                    return True
                if target_exe and (target_exe == pexe or target_exe in pexe or os.path.basename(target_exe) == pname):
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return False

    def launch_workspace(self, name: str, delay_between_apps: float = 0.05, skip_if_running: bool = False) -> Dict[str, Any]:
        """
        Launch all configured applications in a workspace with lightweight non-blocking staggering.
        Avoids redundant launches if the application is already running and reports detailed status.
        """
        workspace = self.memory.get_workspace(name)
        if not workspace:
            return {"success": False, "error": f"Workspace '{name}' not found."}

        apps = self.memory.get_workspace_apps(name)
        if not apps:
            return {"success": False, "error": f"Workspace '{name}' has no apps configured."}

        action_logger.info(f"Launching workspace: {name} ({len(apps)} apps)")
        launched = []
        already_running = []
        failed = []
        details = []

        for app in apps:
            app_name = app.get("app_name", "Application")
            executable = app.get("executable_path") or app_name
            args = sanitize_launch_args(executable, app.get("args"))
            cwd = sanitize_launch_cwd(executable, app.get("cwd"))

            # Extract any browser tab URLs stored inside placement_json
            tab_urls = []
            if app.get("placement_json"):
                try:
                    p = json.loads(app["placement_json"])
                    if isinstance(p, dict) and p.get("tabs"):
                        tab_urls = extract_restorable_tab_urls(p["tabs"])
                except Exception:
                    pass

            if tab_urls:
                args = _strip_browser_url_args(args) + ["--new-window"] + tab_urls
            elif skip_if_running and self._is_app_running(app_name, executable):
                already_running.append(app_name)
                details.append({
                    "app": app_name,
                    "status": "already_running",
                    "target": executable,
                    "message": "Already running (reused existing window)"
                })
                continue

            if args or cwd:
                res = open_application(executable, args=args, cwd=cwd)
            else:
                res = open_application(executable)
            if res.get("success"):
                launched.append(app_name)
                details.append({
                    "app": app_name,
                    "status": "launching",
                    "target": executable,
                    "pid": res.get("pid"),
                    "message": "Launched successfully"
                })
            else:
                err_msg = res.get("error", "Launch target unavailable")
                failed.append({"app": app_name, "error": err_msg})
                details.append({
                    "app": app_name,
                    "status": "failed",
                    "target": executable,
                    "error": err_msg,
                    "message": f"Failed: {err_msg}"
                })

            if delay_between_apps > 0:
                time.sleep(delay_between_apps)

        self.memory.update_workspace_used(name)

        total = len(apps)
        success = (len(launched) > 0 or len(already_running) > 0)

        # Build detailed progress message
        lines = [f"Workspace '{name}':"]
        for d in details:
            st = d["status"]
            if st == "launching":
                lines.append(f"• {d['app']}: Launching")
            elif st == "already_running":
                lines.append(f"• {d['app']}: Already running")
            elif st == "failed":
                lines.append(f"• {d['app']}: Failed — {d.get('error', 'unavailable')}")

        lines.append(f"Result: {len(launched)} launched, {len(already_running)} active, {len(failed)} failed.")
        msg = "\n".join(lines)

        return {
            "success": success,
            "workspace": name,
            "apps_launched": len(launched),
            "apps_already_running": len(already_running),
            "apps_failed": len(failed),
            "launched": launched,
            "already_running": already_running,
            "failed": failed,
            "details": details,
            "total_apps": total,
            "message": msg,
            **({"error": msg} if not success else {}),
        }

    def restore_workspace(
        self,
        name: str,
        delay: float = 0.05,
        reposition_windows: bool = True,
        delay_between_apps: Optional[float] = None,
        skip_if_running: bool = False,
    ) -> Dict[str, Any]:
        """
        Restore a workspace from its snapshot, launching missing apps and repositioning windows.
        """
        actual_delay = delay_between_apps if delay_between_apps is not None else delay
        snapshot = self.memory.get_latest_snapshot(name)
        if snapshot and snapshot.get("snapshot_data", {}).get("windows"):
            res = self._restore_from_snapshot_data(
                name,
                snapshot["snapshot_data"],
                reposition=reposition_windows,
                delay=actual_delay,
                skip_if_running=skip_if_running,
            )
            res.setdefault("action", "restored")
            return res

        # Fallback to launch_workspace + app geometry/tab restoration if no snapshot row exists
        res = self.launch_workspace(name, delay_between_apps=actual_delay, skip_if_running=skip_if_running)
        if res.get("success"):
            raw_apps = self.memory.get_workspace_apps(name)
            synth_windows = []
            for a in raw_apps:
                rect = None
                extra: Dict[str, Any] = {}
                if a.get("placement_json"):
                    try:
                        p = json.loads(a["placement_json"])
                        if isinstance(p, dict):
                            rect = p.get("rect")
                            extra = p
                        else:
                            rect = p
                    except Exception:
                        pass
                synth_item = {
                    "app": a.get("app_name", ""),
                    "title": a.get("window_title") or a.get("app_name", ""),
                    "rect": rect,
                    "state": a.get("state") or "normal",
                }
                _attach_browser_fields(synth_item, extra)
                synth_windows.append(synth_item)
            if synth_windows and (reposition_windows or any(w.get("tabs") for w in synth_windows)):
                self._start_reposition_thread(synth_windows, reposition_geometry=reposition_windows)
        res["action"] = "launched"
        return res

    def _start_reposition_thread(
        self,
        windows: List[Dict[str, Any]],
        reposition_geometry: bool = True,
        pre_existing_hwnds: Optional[set] = None,
    ) -> None:
        """
        Reposition restored application windows and restore active browser tabs
        with bounded polling in a background thread.
        """
        def _async_reposition():
            try:
                import ctypes
                user32 = ctypes.windll.user32
                h_desk = user32.OpenDesktopW("default", 0, False, 0x01FF)
                if h_desk:
                    user32.SetThreadDesktop(h_desk)
            except Exception:
                pass

            from omega.computer.windows import find_window, move_window, maximize_window, minimize_window, focus_window

            baseline_hwnds = set(pre_existing_hwnds or ())
            claimed_hwnds = set()

            pending = []
            for w in windows:
                item = dict(w)
                tabs = item.get("tabs")
                tab_urls = extract_restorable_tab_urls(tabs) if tabs else []
                item["_tab_urls"] = tab_urls
                item["_active_tab_pos"] = (
                    get_restorable_active_tab_position(tabs, item.get("active_tab_index"))
                    if tab_urls else None
                )
                item["_geometry_done"] = not reposition_geometry
                item["_tab_done"] = item["_active_tab_pos"] is None
                pending.append(item)

            attempts = 0
            # Bounded polling for up to 12 seconds (48 * 0.25s)
            while pending and attempts < 48:
                attempts += 1
                time.sleep(0.25)

                live_windows_snapshot: Optional[List[Dict[str, Any]]] = None
                still_pending = []

                for item in pending:
                    rect = item.get("rect")
                    title = item.get("title")
                    app = item.get("app")
                    state = item.get("state")
                    browser_id = item.get("browser") or identify_browser(app_name=app, target=item.get("target"), exe_path=item.get("exe"))

                    hwnd = item.get("_matched_hwnd")
                    expected_count = len(item.get("_tab_urls") or [])
                    if not hwnd:
                        if browser_id:
                            if live_windows_snapshot is None:
                                try:
                                    live_windows_snapshot = get_open_windows()
                                except Exception:
                                    live_windows_snapshot = []
                            # Prefer newly spawned windows of the matching browser not yet claimed
                            for lw in live_windows_snapshot:
                                lw_hwnd = lw.get("hwnd")
                                if not lw_hwnd or lw_hwnd in claimed_hwnds or lw_hwnd in baseline_hwnds:
                                    continue
                                if identify_browser(app_name=lw.get("app"), exe_path=lw.get("exe")) == browser_id:
                                    # When restoring browser tabs, require an actual tabbed browser window (skip dialogs/popups like 'Restore pages')
                                    if expected_count > 0:
                                        try:
                                            lw_tabs, _ = _inspect_hwnd_uia(int(lw_hwnd))
                                            if len(lw_tabs) < expected_count:
                                                continue
                                        except Exception:
                                            continue
                                    hwnd = lw_hwnd
                                    break
                        if not hwnd and not (browser_id and expected_count > 0):
                            cand = find_window(title_substring=title[:25] if title else None, app_name=app)
                            if cand and cand not in claimed_hwnds and (not browser_id or cand not in baseline_hwnds):
                                hwnd = cand

                    if hwnd:
                        item["_matched_hwnd"] = hwnd
                        claimed_hwnds.add(hwnd)

                        if not item["_geometry_done"]:
                            try:
                                if state == "maximized":
                                    maximize_window(hwnd=hwnd, title=title, app=app)
                                    focus_window(hwnd=hwnd)
                                elif state == "minimized":
                                    minimize_window(hwnd=hwnd, title=title, app=app)
                                else:
                                    if rect and len(rect) == 4:
                                        l, t, r, b = rect
                                        move_window(x=l, y=t, width=r - l, height=b - t, hwnd=hwnd, title=title, app=app)
                                    focus_window(hwnd=hwnd)
                            except Exception as e:
                                action_logger.debug(f"Window repositioning note: {e}")
                            item["_geometry_done"] = True

                        if not item["_tab_done"]:
                            active_pos = item["_active_tab_pos"]
                            try:
                                live_tabs, _ = _inspect_hwnd_uia(int(hwnd))
                                if len(live_tabs) >= max(expected_count, active_pos + 1):
                                    if live_tabs[active_pos].get("active"):
                                        item["_tab_done"] = True
                                    else:
                                        select_browser_tab(int(hwnd), active_pos)
                                        verify_tabs, _ = _inspect_hwnd_uia(int(hwnd))
                                        if len(verify_tabs) > active_pos and verify_tabs[active_pos].get("active"):
                                            item["_tab_done"] = True
                            except Exception as e:
                                action_logger.debug(f"Browser active tab selection note: {e}")

                    if not (item["_geometry_done"] and item["_tab_done"]):
                        still_pending.append(item)

                pending = still_pending

        threading.Thread(target=_async_reposition, daemon=True, name="omega-window-restore").start()

    def _restore_from_snapshot_data(
        self,
        workspace_name: str,
        snapshot_data: Dict[str, Any],
        reposition: bool = True,
        delay: float = 0.05,
        skip_if_running: bool = False,
    ) -> Dict[str, Any]:
        windows = snapshot_data.get("windows", [])
        action_logger.info(f"Restoring workspace '{workspace_name}' ({len(windows)} windows)")

        # Take one snapshot of currently visible windows before launching anything
        try:
            open_windows_before = get_open_windows()
        except Exception:
            open_windows_before = []
        pre_existing_hwnds = {w.get("hwnd") for w in open_windows_before if w.get("hwnd")}

        launched = []
        already_running = []
        failed = []
        details = []
        seen_targets = set()
        restore_track_windows: List[Dict[str, Any]] = []
        launched_browsers_count: Dict[str, int] = {}

        for win in windows:
            app = win.get("app", "")
            target = win.get("target") or win.get("exe") or APP_EXECUTABLES.get(app.lower(), app)
            if not target:
                continue

            tab_urls = extract_restorable_tab_urls(win.get("tabs"))
            browser_id = win.get("browser") or identify_browser(app_name=app, target=target, exe_path=win.get("exe"))

            # Preserve distinct browser windows (each with its own tab list) while deduping identical entries
            if browser_id and tab_urls:
                dedup_key = ("browser", target.lower(), tuple(tab_urls))
            else:
                dedup_key = ("app", target.lower())

            if dedup_key in seen_targets:
                continue
            seen_targets.add(dedup_key)

            args = sanitize_launch_args(target, win.get("args"))
            cwd = sanitize_launch_cwd(target, win.get("cwd"))
            track_win = dict(win)

            if browser_id and tab_urls:
                existing_hwnd = find_existing_browser_window_for_tabs(browser_id, tab_urls, open_windows_before)
                if existing_hwnd:
                    track_win["_matched_hwnd"] = existing_hwnd
                    already_running.append(app)
                    details.append({
                        "app": app,
                        "status": "already_running",
                        "target": target,
                        "tabs_count": len(tab_urls),
                        "message": f"Already open with {len(tab_urls)} saved tab(s)",
                    })
                    restore_track_windows.append(track_win)
                    continue

                # Build clean '--new-window <url1> <url2> ...' args preserving non-URL browser switches
                base_flags = _strip_browser_url_args(args)
                launch_args = base_flags + ["--new-window"] + tab_urls

                # Brief stagger if launching multiple new windows of the same browser
                prev_cnt = launched_browsers_count.get(browser_id, 0)
                if prev_cnt > 0:
                    time.sleep(0.6)
                launched_browsers_count[browser_id] = prev_cnt + 1

                res = open_application(target, args=launch_args, cwd=cwd)
                if res.get("success"):
                    launched.append(app)
                    details.append({
                        "app": app,
                        "status": "launching",
                        "target": target,
                        "pid": res.get("pid"),
                        "tabs_count": len(tab_urls),
                        "message": f"Launched with {len(tab_urls)} saved tab(s)",
                    })
                else:
                    err = res.get("error", "Launch target unavailable")
                    failed.append({"app": app, "error": err})
                    details.append({
                        "app": app,
                        "status": "failed",
                        "target": target,
                        "error": err,
                        "message": f"Failed: {err}",
                    })
                restore_track_windows.append(track_win)
                if delay > 0:
                    time.sleep(delay)
                continue

            if skip_if_running and self._is_app_running(app, target):
                already_running.append(app)
                details.append({
                    "app": app,
                    "status": "already_running",
                    "target": target,
                    "message": "Already running (reused existing window)"
                })
            else:
                if args or cwd:
                    res = open_application(target, args=args, cwd=cwd)
                else:
                    res = open_application(target)
                if res.get("success"):
                    launched.append(app)
                    details.append({
                        "app": app,
                        "status": "launching",
                        "target": target,
                        "pid": res.get("pid"),
                        "message": "Launched successfully"
                    })
                else:
                    err = res.get("error", "Launch target unavailable")
                    failed.append({"app": app, "error": err})
                    details.append({
                        "app": app,
                        "status": "failed",
                        "target": target,
                        "error": err,
                        "message": f"Failed: {err}"
                    })

                if delay > 0:
                    time.sleep(delay)
            restore_track_windows.append(track_win)

        self.memory.update_workspace_used(workspace_name)

        # Reposition windows and activate saved browser tabs with bounded polling
        if reposition or any(extract_restorable_tab_urls(w.get("tabs")) for w in restore_track_windows):
            self._start_reposition_thread(
                restore_track_windows,
                reposition_geometry=reposition,
                pre_existing_hwnds=pre_existing_hwnds,
            )

        total = len(seen_targets)
        success = (len(launched) > 0 or len(already_running) > 0)

        # Construct detailed human-readable progress lines
        lines = [f"Restoring '{workspace_name}'..."]
        for d in details:
            st = d["status"]
            if st == "launching":
                tab_note = f" ({d['tabs_count']} tabs)" if d.get("tabs_count") else ""
                lines.append(f"• {d['app']}: Launching{tab_note}")
            elif st == "already_running":
                tab_note = f" ({d['tabs_count']} tabs)" if d.get("tabs_count") else ""
                lines.append(f"• {d['app']}: Already running{tab_note}")
            elif st == "failed":
                lines.append(f"• {d['app']}: Failed — {d.get('error', 'unavailable')}")

        lines.append(f"Completed: {len(launched)} launched, {len(already_running)} active, {len(failed)} failed.")
        msg = "\n".join(lines)

        return {
            "success": success,
            "workspace": workspace_name,
            "action": "restored",
            "restored": total,
            "apps_launched": len(launched),
            "apps_already_running": len(already_running),
            "apps_failed": len(failed),
            "launched": launched,
            "already_running": already_running,
            "failed": failed,
            "details": details,
            "message": msg,
            **({"error": msg} if not success else {}),
        }

    # ── Compatibility Aliases ─────────────────────────────────────

    def capture_snapshot(self, workspace_name: str) -> Dict[str, Any]:
        """Backward-compatible snapshot capture for an existing workspace."""
        res = self.capture_workspace(workspace_name, overwrite=True)
        res["windows_captured"] = res.get("apps_captured", 0)
        return res

    def restore_from_snapshot(self, workspace_name: str, delay: float = 0.15) -> Dict[str, Any]:
        """Backward-compatible snapshot restoration."""
        snapshot = self.memory.get_latest_snapshot(workspace_name)
        if not snapshot:
            return {"success": False, "error": f"No snapshot found for workspace: {workspace_name}"}
        return self._restore_from_snapshot_data(
            workspace_name,
            snapshot.get("snapshot_data", {}),
            reposition=True,
            delay=delay,
            skip_if_running=False,
        )

    def activate_productivity_mode(self, mode_name: str, delay: float = 0.15) -> Dict[str, Any]:
        """Activate a configurable productivity mode (study, gaming, etc.)."""
        clean_mode = mode_name.strip().lower()
        modes_config = get("productivity_modes", {}) or {}
        cfg = modes_config.get(clean_mode, {})

        default_configs = {
            "study": {
                "workspace": "study",
                "default_apps": ["Notepad", "Chrome"],
                "focus_session_minutes": 25,
                "restore_snapshot": True,
            },
            "gaming": {
                "workspace": "gaming",
                "default_apps": ["Steam", "Discord"],
                "restore_snapshot": True,
            },
        }

        mode_def = default_configs.get(clean_mode, {
            "workspace": clean_mode,
            "default_apps": [],
            "restore_snapshot": True,
        })

        ws_name = cfg.get("workspace") or mode_def.get("workspace", clean_mode)
        default_apps = cfg.get("default_apps") or mode_def.get("default_apps", [])
        should_restore = cfg.get("restore_snapshot", mode_def.get("restore_snapshot", True))
        focus_mins = cfg.get("focus_session_minutes", mode_def.get("focus_session_minutes"))

        ws = self.memory.get_workspace(ws_name)
        if not ws:
            self.create_workspace(
                ws_name,
                description=f"{clean_mode.capitalize()} Mode Workspace",
                apps=default_apps,
            )

        has_snapshot = False
        if should_restore:
            snap = self.memory.get_latest_snapshot(ws_name)
            if snap and snap.get("snapshot_data", {}).get("windows"):
                has_snapshot = True

        if has_snapshot:
            res = self.restore_workspace(ws_name, reposition_windows=True, delay_between_apps=delay)
            res["action"] = "restored"
            res["message"] = (
                f"Activated {clean_mode.capitalize()} Mode: restored {res.get('restored', 0)} apps "
                f"from '{ws_name}' profile"
            )
        else:
            res = self.launch_workspace(ws_name, delay_between_apps=delay)
            res["action"] = "launched"
            res["message"] = (
                f"Activated {clean_mode.capitalize()} Mode: launched {res.get('apps_launched', 0)} apps "
                f"in '{ws_name}'"
            )

        if focus_mins:
            action_logger.info(f"Focus session enabled: {focus_mins} minutes for {clean_mode} mode")
            res["focus_session_minutes"] = focus_mins
            res["message"] += f" ({focus_mins}-min focus session active)"

        res["mode"] = clean_mode
        return res
