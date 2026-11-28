"""
OmegaService — facade for the API layer.

Wires the query router, search service, planner, executor and action
history into one object so FastAPI routes stay thin. All heavy imports are
lazy / Windows-guarded so tests run on any OS.
"""

import os
import threading

from jarvis.logger import setup_logger
from omega.history import ActionHistory
from omega.router import Mode, route
from omega.ai.planner import (
    build_plan, validate_plan, plan_risk, needs_confirmation,
    execute_plan, ActionPlan, PlanOutcome, RISK_LEVEL_1, RISK_LEVEL_2,
    RISK_LEVEL_3,
)

logger = setup_logger("omega.service")


class OmegaService:
    def __init__(self, api_url="http://127.0.0.1:8000", api_key=""):
        self.history = ActionHistory()
        self.api_url = api_url
        self.api_key = api_key
        self._search = None
        self._search_lock = threading.Lock()

    # ── Search ────────────────────────────────────────────────────

    @property
    def search(self):
        """Lazy search service (builds index in background thread)."""
        if self._search is None:
            with self._search_lock:
                if self._search is None:
                    from omega.search.service import SearchService
                    self._search = SearchService(
                        api_url=self.api_url, api_key=self.api_key,
                        history=self.history,
                    )
        return self._search

    def search_index_ready(self):
        return self._search is not None

    # ── Router ────────────────────────────────────────────────────

    def classify(self, text):
        m = route(text)
        return {"mode": m.value, "text": text}

    # ── Planning + execution ──────────────────────────────────────

    def plan(self, text):
        """Build + validate a plan without executing. Returns dict."""
        plan = build_plan(text)
        ok, err = validate_plan(plan)
        if not ok:
            return {"error": err, "plan": None, "risk": RISK_LEVEL_3}
        return {
            "plan": plan.model_dump(),
            "risk": plan_risk(plan),
            "needs_confirmation": needs_confirmation(plan),
        }

    def confirm_and_execute(self, text, workspace_launcher=None):
        """
        Full pipeline for an approved plan: build -> validate -> execute.
        The API layer calls this only after the user confirmed L2 plans.
        """
        plan = build_plan(text)

        def _ws(target):
            if workspace_launcher:
                return workspace_launcher(target)
            # Fallback: use the WorkspaceManager directly
            try:
                from jarvis.workspaces import WorkspaceManager
                wm = WorkspaceManager()
                if target.startswith("__mode__:"):
                    mode_name = target.split(":", 1)[1]
                    return wm.activate_productivity_mode(mode_name)
                elif target.startswith("__restore__:"):
                    ws_name = target.split(":", 1)[1]
                    return wm.restore_workspace(ws_name)
                elif target.startswith("__save_workspace__:"):
                    ws_name = target.split(":", 1)[1]
                    return wm.capture_workspace(ws_name)
                elif target.startswith("__delete_workspace__:"):
                    ws_name = target.split(":", 1)[1]
                    return wm.delete_workspace(ws_name)
                elif target == "__list_workspaces__":
                    workspaces = wm.list_workspaces()
                    names = [w["name"] for w in workspaces]
                    return {
                        "success": True,
                        "workspaces": workspaces,
                        "message": f"Saved workspaces: {', '.join(names) if names else 'None'}",
                    }
                elif target.startswith("__workspace__:"):
                    ws_name = target.split(":", 1)[1]
                    res = wm.launch_workspace(ws_name)
                    n = res.get("apps_launched", 0)
                    res.setdefault("message", f"Launched workspace '{ws_name}' ({n} apps)")
                    return res
                else:
                    res = wm.launch_workspace(target)
                    n = res.get("apps_launched", 0)
                    res.setdefault("message", f"Launched workspace '{target}' ({n} apps)")
                    return res
            except Exception as e:
                return {"success": False, "error": str(e)}

        plan, outcomes, all_ok = execute_plan(
            plan, history=self.history, query=text,
            workspace_launcher=_ws,
        )
        return {
            "intent": plan.intent,
            "say": plan.say,
            "risk": plan_risk(plan),
            "outcomes": [o.model_dump() for o in outcomes],
            "success": all_ok,
        }

    def execute_step(self, tool, args, query=""):
        """Execute a single whitelisted tool (used by launcher item exec)."""
        from omega.computer.executor import execute_tool
        res = execute_tool(tool, args, history=self.history, query=query)
        return res

    # ── Launcher items ────────────────────────────────────────────

    def launch_item(self, item):
        """
        Execute a search-result item (launcher entry point).
        Records usage for frequency ranking. Returns dict with outcome;
        type 'ai' items return {"kind": "ai"} so the UI switches to chat.
        """
        itype = item.get("type", "")
        item_id = item.get("id", "")
        title = item.get("title", "")
        self.history.record_usage(item_id, title)

        if item.get("record_only"):
            return {"kind": "done", "success": True, "message": f"Recorded usage for {title}"}

        if itype == "ai":
            return {
                "kind": "ai",
                "query": item.get("command", title),
                "action": item.get("action", ""),
                "path": item.get("path", "") or item.get("target", ""),
                "title": item.get("title", ""),
                "file_name": item.get("file_name", "") or item.get("title", ""),
            }

        if itype == "workspace":
            raw_cmd = item.get("command", "") or item.get("target", "") or item.get("title", "")
            try:
                from jarvis.workspaces import WorkspaceManager
                wm = WorkspaceManager()
                if raw_cmd == "__capture_preview__":
                    return {
                        "kind": "done",
                        "view": "preview",
                        "success": True,
                        "message": "Opening workspace capture preview",
                    }
                elif raw_cmd == "__create_workspace__":
                    return {
                        "kind": "done",
                        "view": "editor",
                        "success": True,
                        "message": "Opening workspace editor",
                    }
                elif raw_cmd.startswith("__save_workspace__:"):
                    ws_name = raw_cmd.split(":", 1)[1].strip()
                    res = wm.capture_workspace(ws_name)
                    if hasattr(self, "search") and hasattr(self.search, "_fetch_workspaces"):
                        self.search._fetch_workspaces()
                        self.search._assemble()
                    self.history.record(tool="capture_workspace",
                                        args={"name": ws_name},
                                        status="executed" if res.get("success") else "failed",
                                        query=f"save workspace as {ws_name}")
                    return {
                        "kind": "done",
                        "view": "progress",
                        "success": res.get("success", False),
                        "message": res.get("message") or f"Saved workspace '{ws_name}' ({res.get('apps_captured', 0)} apps).",
                        "apps": res.get("apps", []),
                        "result": res,
                    }
                elif raw_cmd.startswith("__restore__:"):
                    ws_name = raw_cmd.split(":", 1)[1].strip()
                    res = wm.restore_workspace(ws_name, reposition_windows=True, delay_between_apps=0.05)
                    self.history.record(tool="restore_workspace",
                                        args={"name": ws_name},
                                        status="executed" if res.get("success") else "failed",
                                        query=f"restore workspace {ws_name}")
                    return {
                        "kind": "done",
                        "view": "progress",
                        "success": res.get("success", False),
                        "message": res.get("message") or f"Restored workspace '{ws_name}'.",
                        "result": res,
                        "details": res.get("details"),
                    }
                elif raw_cmd.startswith("__duplicate_workspace__:"):
                    parts = raw_cmd.split(":", 2)
                    old_ws = parts[1].strip()
                    new_ws = parts[2].strip() if len(parts) > 2 else f"{old_ws}_copy"
                    res = wm.duplicate_workspace(old_ws, new_ws)
                    if hasattr(self, "search") and hasattr(self.search, "_fetch_workspaces"):
                        self.search._fetch_workspaces()
                        self.search._assemble()
                    return {
                        "kind": "done",
                        "view": "list",
                        "success": res.get("success", False),
                        "message": res.get("message"),
                        "result": res,
                    }
                elif raw_cmd.startswith("__rename_workspace__:"):
                    parts = raw_cmd.split(":", 2)
                    old_ws = parts[1].strip()
                    new_ws = parts[2].strip()
                    res = wm.rename_workspace(old_ws, new_ws)
                    if hasattr(self, "search") and hasattr(self.search, "_fetch_workspaces"):
                        self.search._fetch_workspaces()
                        self.search._assemble()
                    return {
                        "kind": "done",
                        "view": "list",
                        "success": res.get("success", False),
                        "message": res.get("message"),
                        "result": res,
                    }
                elif raw_cmd.startswith("__delete_workspace__:"):
                    ws_name = raw_cmd.split(":", 1)[1].strip()
                    res = wm.delete_workspace(ws_name)
                    if hasattr(self, "search") and hasattr(self.search, "_fetch_workspaces"):
                        self.search._fetch_workspaces()
                        self.search._assemble()
                    self.history.record(tool="delete_workspace",
                                        args={"name": ws_name},
                                        status="executed" if res.get("success") else "failed",
                                        query=f"delete workspace {ws_name}")
                    return {
                        "kind": "done",
                        "view": "list",
                        "success": res.get("success", False),
                        "message": res.get("message") or f"Deleted workspace '{ws_name}'.",
                    }
                elif raw_cmd == "__list_workspaces__":
                    workspaces = wm.list_workspaces()
                    names = [w["name"] for w in workspaces]
                    lines = [f"• {w['name']} ({w.get('app_count', 0)} apps)" for w in workspaces]
                    msg = f"Saved Workspaces ({len(names)}):\n" + "\n".join(lines) if names else "No saved workspaces found."
                    return {
                        "kind": "done",
                        "view": "list",
                        "success": True,
                        "workspaces": workspaces,
                        "message": msg,
                    }
                else:
                    ws_name = raw_cmd.replace("__workspace__:", "").strip()
                    res = wm.restore_workspace(ws_name, reposition_windows=True, delay_between_apps=0.05)
                    self.history.record(tool="restore_workspace",
                                        args={"name": ws_name},
                                        status="executed" if res.get("success") else "failed",
                                        query=f"restore workspace {ws_name}")
                    return {
                        "kind": "done",
                        "view": "progress",
                        "success": res.get("success", False),
                        "message": res.get("message") or f"Restored workspace '{ws_name}'.",
                        "result": res,
                        "details": res.get("details"),
                    }
            except Exception as e:
                logger.error(f"Workspace launch failed: {e}")
                return {"kind": "done", "success": False, "message": str(e)}

        target = item.get("target") or item.get("path") or item.get("command", "")
        path = item.get("path") or item.get("target") or item.get("command", "")
        command = item.get("command", "")

        if itype == "app":
            if item.get("uwp") or str(target).startswith("shell:"):
                import os as _os
                try:
                    _os.startfile(str(target))
                    return {"kind": "done", "success": True, "message": f"Opened {title}"}
                except Exception as e:
                    return {"kind": "done", "success": False, "message": f"Could not open {title}: {e}"}

            # Direct file/shortcut resolution
            eff_path = path if (path and os.path.exists(path)) else target
            if eff_path and (str(eff_path).lower().endswith(".lnk") or (os.path.exists(eff_path) and str(eff_path).lower().endswith(".exe"))):
                res = self.execute_step("open_path", {"path": eff_path}, query=title)
            else:
                app_target = command or target or path
                res = self.execute_step("open_application", {"app_name": app_target}, query=title)

            ok = res.get("success", False)
            return {
                "kind": "done",
                "success": ok,
                "message": f"Launched {title}" if ok else res.get("error", f"Could not launch {title}"),
            }

        if itype in ("file", "folder"):
            # Check target first, then fallback to path if target is empty or invalid
            cand = target if (target and os.path.exists(target)) else path
            eff_path = os.path.normpath(cand) if cand else ""
            res = self.execute_step("open_path", {"path": eff_path}, query=title)
            ok = res.get("success", False)
            return {
                "kind": "done",
                "success": ok,
                "message": f"Opened {title}" if ok else res.get("error", f"Could not open {title}"),
            }

        if itype == "history":
            return {"kind": "done", "success": True, "message": f"Search: {command or title}", "query": command or title}

        if itype == "settings":
            import os as _os
            try:
                _os.startfile(command)
                return {"kind": "done", "success": True, "message": f"Opened {title}"}
            except Exception as e:
                return {"kind": "done", "success": False, "message": str(e)}

        if itype == "action":
            if command == "system_info":
                try:
                    from jarvis.actions import get_system_info
                    info = get_system_info()
                    if info.get("success"):
                        msg = (f"CPU {info['cpu_percent']}% | RAM "
                               f"{info['ram_percent']}% "
                               f"({info['ram_used_gb']}/{info['ram_total_gb']} GB) | "
                               f"Disk {info['disk_percent']}%")
                    else:
                        msg = info.get("error", "System info unavailable")
                except Exception as e:
                    msg = str(e)
                return {"kind": "info", "success": True, "message": msg}
            if "LockWorkStation" in command or command == "lock":
                try:
                    import ctypes
                    ctypes.windll.user32.LockWorkStation()
                    return {"kind": "done", "success": True, "message": "Workstation locked"}
                except Exception as e:
                    return {"kind": "done", "success": False, "message": str(e)}
            if command == "shutdown":
                try:
                    import subprocess
                    subprocess.Popen(["shutdown", "/s", "/t", "60"])
                    return {"kind": "done", "success": True, "message": "System shutdown scheduled in 60s (run 'shutdown /a' to abort)"}
                except Exception as e:
                    return {"kind": "done", "success": False, "message": str(e)}
            if command == "restart":
                try:
                    import subprocess
                    subprocess.Popen(["shutdown", "/r", "/t", "60"])
                    return {"kind": "done", "success": True, "message": "System restart scheduled in 60s (run 'shutdown /a' to abort)"}
                except Exception as e:
                    return {"kind": "done", "success": False, "message": str(e)}
            if command == "sleep":
                try:
                    import os as _os
                    _os.system("rundll32.exe powrprof.dll,SetSuspendState 0,1,0")
                    return {"kind": "done", "success": True, "message": "Entering sleep mode"}
                except Exception as e:
                    return {"kind": "done", "success": False, "message": str(e)}
            return {"kind": "done", "success": False,
                    "message": f"Unsupported action: {command}"}

        return {"kind": "done", "success": False,
                "message": f"Unknown item type: {itype}"}

    # ── History ───────────────────────────────────────────────────

    def history_recent(self, limit=50):
        return self.history.get_recent(limit=limit)

    def undo(self, entry_id):
        return self.history.undo(entry_id)


# Module-level singleton used by the API layer
_service = None
_service_lock = threading.Lock()


def get_omega_service(api_url="http://127.0.0.1:8000", api_key=""):
    global _service
    if _service is None:
        with _service_lock:
            if _service is None:
                _service = OmegaService(api_url=api_url, api_key=api_key)
    return _service
