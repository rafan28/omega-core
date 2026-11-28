"""
Action Planner for Omega Core.

Turns natural language into a validated ActionPlan (Pydantic), classifies
risk, and drives the Plan -> Validate -> Risk -> Permission -> Execute ->
Verify pipeline. The LLM never executes anything and never touches a shell:
it can only emit plans whose tools/args exist in the executor whitelist.

Hazard classes (delete / shell / registry / kill untracked / network) are
not representable in the plan schema — they cannot be planned at all.
"""

import json
import os
import re
import time
import threading
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field, field_validator
from jarvis.logger import setup_logger
from omega.computer.executor import TOOL_TABLE

logger = setup_logger("omega.planner")

# ─── Risk classification ─────────────────────────────────────────

RISK_LEVEL_1 = "safe"       # auto-execute
RISK_LEVEL_2 = "confirm"    # user confirms in overlay
RISK_LEVEL_3 = "forbidden"  # not representable / always blocked

RISK_BY_TOOL = {
    # L1 — safe, auto-execute
    "open_application": RISK_LEVEL_1,
    "focus_application": RISK_LEVEL_1,
    "open_path": RISK_LEVEL_1,
    "reveal_path": RISK_LEVEL_1,
    "search_files": RISK_LEVEL_1,
    "open_settings": RISK_LEVEL_1,
    "get_volume": RISK_LEVEL_1,
    "minimize_window": RISK_LEVEL_1,
    "maximize_window": RISK_LEVEL_1,
    "restore_window": RISK_LEVEL_1,
    "focus_window": RISK_LEVEL_1,
    "snap_window": RISK_LEVEL_1,
    "move_window": RISK_LEVEL_1,
    "take_screenshot": RISK_LEVEL_1,
    "set_clipboard": RISK_LEVEL_1,

    # L2 — potentially disruptive, ask in overlay
    "close_application": RISK_LEVEL_2,
    "close_window": RISK_LEVEL_2,
    "create_folder": RISK_LEVEL_2,
    "create_file": RISK_LEVEL_2,
    "rename_path": RISK_LEVEL_2,
    "move_path": RISK_LEVEL_2,
    "copy_path": RISK_LEVEL_2,
    "set_volume_level": RISK_LEVEL_2,
    "set_muted": RISK_LEVEL_2,
    "type_text": RISK_LEVEL_2,
    "press_hotkey": RISK_LEVEL_2,
    "paste_clipboard": RISK_LEVEL_2,

    # L3 — forbidden (never in TOOL_TABLE either)
    "delete_file": RISK_LEVEL_3,
    "delete_folder": RISK_LEVEL_3,
    "run_shell": RISK_LEVEL_3,
    "modify_registry": RISK_LEVEL_3,
}

# ─── Plan schema ──────────────────────────────────────────────────


class PlanStep(BaseModel):
    tool: str
    args: Dict[str, Any] = Field(default_factory=dict)
    describe: str = ""

    @field_validator("tool")
    @classmethod
    def tool_must_exist(cls, v):
        if v not in TOOL_TABLE:
            raise ValueError(f"tool '{v}' is not in the executor whitelist")
        return v


class ActionPlan(BaseModel):
    intent: str = "open_apps"
    say: str = ""
    steps: List[PlanStep] = Field(default_factory=list)

    @field_validator("steps")
    @classmethod
    def max_five_steps(cls, v):
        if len(v) > 5:
            raise ValueError("plan may not exceed 5 steps")
        return v


class PlanOutcome(BaseModel):
    """What the executor did for one step."""
    tool: str
    args: Dict[str, Any] = Field(default_factory=dict)
    status: str                     # executed | confirmed_needed | failed | blocked
    message: str = ""
    verification: Dict[str, Any] = Field(default_factory=dict)
    reversible: bool = False
    undo_data: Optional[Dict[str, Any]] = None


def classify_risk(tool: str) -> str:
    """Risk tier for a tool; unknown tools are forbidden by default."""
    return RISK_BY_TOOL.get(tool, RISK_LEVEL_3)


def plan_risk(plan: ActionPlan) -> str:
    """Highest risk among steps determines the plan's tier."""
    risks = [classify_risk(s.tool) for s in plan.steps]
    if not risks:
        return RISK_LEVEL_3
    if RISK_LEVEL_3 in risks:
        return RISK_LEVEL_3
    if RISK_LEVEL_2 in risks:
        return RISK_LEVEL_2
    return RISK_LEVEL_1


# ─── Deterministic (no-LLM) planning for common commands ─────────


def _user_folder(name):
    from omega.computer.files import USER_FOLDERS
    return USER_FOLDERS.get(name.lower())


def _try_deterministic(text):
    """
    Fast paths that never touch the LLM. Returns ActionPlan or None.
    Covers: open X (multi-app), settings pages, volume/mute, screenshots,
    window ops, workspaces.
    """
    t = text.strip().lower()

    # Mute / volume
    if re.fullmatch(r"(mute|unmute)( my)?( computer| pc)?", t):
        return ActionPlan(intent="system_control", say="Toggling mute",
                          steps=[PlanStep(tool="set_muted",
                                          args={"muted": t.startswith("mute")},
                                          describe="Set mute")])
    m = re.fullmatch(r"(?:set )?volume (?:to )?(\d{1,3})\s*%?", t)
    if m:
        return ActionPlan(intent="system_control", say=f"Setting volume to {m.group(1)}%",
                          steps=[PlanStep(tool="set_volume_level",
                                          args={"level": int(m.group(1))},
                                          describe="Set volume")])

    # Settings pages
    page_map = {
        "bluetooth": "bluetooth", "wifi": "wifi", "wi-fi": "wifi",
        "display": "display", "sound": "sound", "network": "network",
        "settings": "settings", "notifications": "notifications",
        "storage": "storage", "about": "about", "task manager": "task_manager",
    }
    m = re.fullmatch(r"open (?:the )?(.+?) settings", t)
    if m and m.group(1) in page_map:
        return ActionPlan(intent="open_system_app", say=f"Opening {m.group(1)} settings",
                          steps=[PlanStep(tool="open_settings",
                                          args={"page": page_map[m.group(1)]},
                                          describe="Open settings page")])
    if re.fullmatch(r"open (?:the )?task manager", t):
        return ActionPlan(intent="open_system_app", say="Opening Task Manager",
                          steps=[PlanStep(tool="open_settings",
                                          args={"page": "task_manager"},
                                          describe="Open Task Manager")])

    # Screenshot
    if re.fullmatch(r"(take a? ?screenshot|screenshot)", t):
        return ActionPlan(intent="system_control", say="Capturing screenshot",
                          steps=[PlanStep(tool="take_screenshot", args={},
                                          describe="Screenshot")])

    # Known user folders
    for fname in ("downloads", "documents", "desktop", "pictures", "music", "videos"):
        if re.fullmatch(rf"open (?:my )?{fname}(?: folder)?", t):
            folder = _user_folder(fname)
            return ActionPlan(intent="file_op", say=f"Opening {fname.capitalize()}",
                              steps=[PlanStep(tool="open_path",
                                              args={"path": folder},
                                              describe=f"Open {fname}")])

    # Productivity modes: Study Mode, Gaming Mode
    m = re.fullmatch(r"(?:activate|start|open|enable)?\s*(study|gaming|focus)\s*mode", t)
    if m:
        mode_name = m.group(1).lower()
        if mode_name == "focus":
            mode_name = "study"
        return ActionPlan(
            intent="productivity_mode",
            say=f"Activating {mode_name.capitalize()} Mode",
            steps=[PlanStep(
                tool="open_application",
                args={"app_name": f"__mode__:{mode_name}"},
                describe=f"Activate {mode_name.capitalize()} Mode",
            )]
        )

    # Restore workspace
    m = re.fullmatch(r"restore(?: my)? workspace (\w[\w -]*)", t) or \
        re.fullmatch(r"restore(?: my)? (\w[\w -]*) workspace", t) or \
        re.fullmatch(r"restore(?: my)? (\w[\w -]*)", t)
    if m:
        ws_name = m.group(1).strip()
        if ws_name not in ("workspace", "desktop", "all"):
            return ActionPlan(
                intent="restore_workspace",
                say=f"Restoring {ws_name} workspace",
                steps=[PlanStep(
                    tool="open_application",
                    args={"app_name": f"__restore__:{ws_name}"},
                    describe=f"Restore {ws_name} workspace",
                )]
            )

    # Save / snapshot current workspace
    m = re.fullmatch(r"(?:save|snapshot|capture)(?: my| the| current)? (?:desktop|workspace|state)(?: as (\w[\w -]*))?", t) or \
        re.fullmatch(r"save (?:current )?(?:workspace|state)(?: as)? (\w[\w -]*)", t)
    if m:
        ws_name = (m.group(1) or "current").strip()
        return ActionPlan(
            intent="capture_workspace",
            say=f"Saving current desktop as {ws_name} workspace",
            steps=[PlanStep(
                tool="open_application",
                args={"app_name": f"__save_workspace__:{ws_name}"},
                describe=f"Save current desktop as {ws_name}",
            )]
        )

    # Delete workspace
    m = re.fullmatch(r"delete(?: my)?(?: workspace)? (\w[\w -]*?)(?: workspace)?", t)
    if m:
        ws_name = m.group(1).strip()
        if ws_name not in ("workspace", "all"):
            return ActionPlan(
                intent="delete_workspace",
                say=f"Deleting {ws_name} workspace",
                steps=[PlanStep(
                    tool="open_application",
                    args={"app_name": f"__delete_workspace__:{ws_name}"},
                    describe=f"Delete workspace {ws_name}",
                )]
            )

    # List workspaces
    if re.fullmatch(r"(?:show|list|get)?(?: all| my)? workspaces", t) or t == "workspaces":
        return ActionPlan(
            intent="list_workspaces",
            say="Listing all workspaces",
            steps=[PlanStep(
                tool="open_application",
                args={"app_name": "__list_workspaces__"},
                describe="List workspaces",
            )]
        )

    # Workspace launch
    m = re.fullmatch(r"(?:launch|open|start)(?: my)? workspace (\w[\w -]*)", t) or \
        re.fullmatch(r"(?:launch|open|start)(?: my)? (\w[\w -]*) workspace", t)
    if m:
        ws_name = m.group(1).strip()
        if ws_name not in ("workspace", "desktop", "all"):
            return ActionPlan(intent="launch_workspace",
                              say=f"Launching {ws_name} workspace",
                              steps=[PlanStep(tool="open_application",
                                              args={"app_name": f"__workspace__:{ws_name}"},
                                              describe="Launch workspace")])

    # Close application (e.g. "close spotify")
    m = re.fullmatch(r"close (?:the )?([a-zA-Z0-9_\-\. ]+)", t)
    if m:
        app_name = m.group(1).strip()
        if app_name not in ("window", "all", "all windows", "all apps"):
            return ActionPlan(
                intent="close_app",
                say=f"Closing {app_name}",
                steps=[PlanStep(
                    tool="close_application",
                    args={"app_name": app_name},
                    describe=f"Close {app_name}",
                )]
            )

    # Multi-app open: "open vscode and terminal and spotify"
    m = re.fullmatch(r"open (.+)", t)
    if m:
        raw = m.group(1)
        parts = [p.strip() for p in re.split(r"\band\b|,", raw) if p.strip()]
        if parts and all(len(p.split()) <= 3 for p in parts):
            steps = [PlanStep(tool="open_application",
                              args={"app_name": p}, describe=f"Open {p}")
                     for p in parts[:5]]
            return ActionPlan(intent="open_apps",
                              say="Opening " + ", ".join(parts[:5]),
                              steps=steps)
    return None


# ─── LLM planner ─────────────────────────────────────────────────


PLANNER_SYSTEM = (
    "You are the action planner for Omega, a local Windows AI layer.\n"
    "Convert the user's request into a JSON action plan using ONLY these tools:\n"
    + "\n".join(
        f"  - {name}: {spec[2]}" for name, spec in TOOL_TABLE.items()
    ) +
    "\n\nRules:\n"
    "- Respond with ONLY a JSON object: "
    '{"intent": str, "say": str, "steps": [{"tool": str, "args": {}, "describe": str}]}\n'
    "- Max 5 steps. Use the most specific tool for the job.\n"
    "- For 'open X' use open_application with a likely exe/app name.\n"
    "- NEVER invent tools. NEVER request shell, delete, or registry actions.\n"
    "- If the request is a question or chat, respond "
    '{"intent": "chat", "say": "<the question>", "steps": []}.\n'
    "- If you cannot fulfill it safely, respond with empty steps."
)


def plan_via_llm(text, timeout_s=None):
    """
    Ask the local LLM for a plan; validate strictly against the whitelist.
    Hard time-bounded: if Ollama is slow or down, planning falls back to
    chat rather than blocking the UI thread.
    """
    if os.environ.get("JARVIS_SKIP_LLM"):
        return None
    try:
        from jarvis.config import get
        timeout_s = timeout_s or int(get("llm_timeout_seconds", 10))
    except Exception:
        timeout_s = 10

    result = {}

    def _run():
        try:
            import ollama
            from jarvis.config import get
            model = get("model", "llama3.2")
            resp = ollama.chat(
                model=model,
                messages=[{"role": "system", "content": PLANNER_SYSTEM},
                          {"role": "user", "content": text}],
                options={"temperature": 0.0},
            )
            raw = resp["message"]["content"].strip()
            start, end = raw.find("{"), raw.rfind("}") + 1
            if start == -1 or end <= start:
                return
            data = json.loads(raw[start:end])
            result["plan"] = ActionPlan(**data)  # validators reject unknown tools
        except Exception as e:
            logger.warning(f"LLM planning failed: {e}")

    th = threading.Thread(target=_run, daemon=True, name="omega-plan-llm")
    th.start()
    th.join(timeout_s)
    return result.get("plan")


# ─── Pipeline ────────────────────────────────────────────────────


def build_plan(text):
    """Deterministic first, LLM fallback. Always returns an ActionPlan."""
    plan = _try_deterministic(text)
    if plan is not None:
        return plan
    plan = plan_via_llm(text)
    if plan is not None and plan.steps:
        return plan
    # Fallback: pure chat
    return ActionPlan(intent="chat", say=text, steps=[])


def validate_plan(plan: ActionPlan):
    """
    Post-construction validation. Returns (ok, error_message).
    Re-checks tool whitelist and arg keys even if built locally.
    """
    for step in plan.steps:
        if step.tool not in TOOL_TABLE:
            return False, f"Unknown tool: {step.tool}"
        allowed = TOOL_TABLE[step.tool][2]
        bad = [k for k in step.args if k not in allowed]
        if bad:
            return False, f"Args not allowed for {step.tool}: {bad}"
        if any(k in {"command", "shell", "cmd", "script", "registry", "delete"}
               for k in step.args):
            return False, "Forbidden argument present."
    if len(plan.steps) > 5:
        return False, "Plan exceeds 5 steps."
    return True, ""


def needs_confirmation(plan: ActionPlan) -> bool:
    return plan_risk(plan) == RISK_LEVEL_2


def execute_plan(plan: ActionPlan, history=None, query="",
                 workspace_launcher=None):
    """
    Run a validated plan through the executor.

    Args:
        workspace_launcher: optional callable(name) -> result used when a
            step targets __workspace__:<name>.
    Returns (plan, outcomes, all_ok).
    """
    from omega.computer.executor import execute_tool

    ok, err = validate_plan(plan)
    if not ok:
        return plan, [PlanOutcome(tool="", status="blocked", message=err)], False

    outcomes = []
    all_ok = True
    for step in plan.steps:
        # Workspace, productivity mode, and restore steps are dispatched via the workspace manager
        args = dict(step.args)
        raw_app = str(args.get("app_name", ""))
        if step.tool == "open_application" and raw_app.startswith(("__workspace__:", "__mode__:", "__restore__:", "__save_workspace__:", "__delete_workspace__:", "__list_workspaces__")):
            if workspace_launcher:
                res = workspace_launcher(raw_app)
                res.setdefault("reversible", False)
                tool_label = (
                    "activate_productivity_mode" if raw_app.startswith("__mode__:")
                    else "restore_workspace" if raw_app.startswith("__restore__:")
                    else "capture_workspace" if raw_app.startswith("__save_workspace__:")
                    else "delete_workspace" if raw_app.startswith("__delete_workspace__:")
                    else "list_workspaces" if raw_app.startswith("__list_workspaces__")
                    else "launch_workspace"
                )
                res["tool"] = tool_label
                outcomes.append(PlanOutcome(
                    tool=tool_label, args={"target": raw_app},
                    status="executed" if res.get("success") else "failed",
                    message=res.get("message", res.get("error", "")),
                    verification=res.get("verification", {}),
                    reversible=False))
                if not res.get("success"):
                    all_ok = False
                continue
            res = {"success": False, "error": f"Workspace target '{raw_app}' not handled"}

        res = execute_tool(step.tool, args, history=history, query=query,
                           intent=plan.intent)
        status = "executed" if res.get("success") else "failed"
        if not res.get("success"):
            all_ok = False
        outcomes.append(PlanOutcome(
            tool=step.tool, args=args, status=status,
            message=res.get("error") or json.dumps(res.get("data", {}))[:200],
            verification=res.get("verification", {}),
            reversible=res.get("reversible", False),
            undo_data=res.get("undo_data"),
        ))
        # Small delay between launching multiple apps
        if step.tool == "open_application" and len(plan.steps) > 1:
            time.sleep(1.0)

    return plan, outcomes, all_ok
