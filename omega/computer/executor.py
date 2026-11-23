"""
Executor for Omega Core.

Runs validated actions against the computer-control modules and verifies
results. This is the ONLY component that touches the computer modules from
the planner pipeline — the planner never executes anything itself.

Every execution is recorded to ActionHistory; undo_data flows through.
"""

import time
from jarvis.logger import setup_logger

logger = setup_logger("omega.executor")

# Per-tool execution entry points. Args are whitelisted per tool in
# omega/ai/planner.py; only whitelisted args ever reach these functions.
TOOL_TABLE = {
    "open_application":  ("omega.computer.applications", "open_application",
                          ["app_name", "app_name_or_path", "args"]),
    "close_application": ("omega.computer.applications", "close_application",
                          ["app_name"]),
    "focus_application": ("omega.computer.applications", "focus_application",
                          ["app_name"]),
    "minimize_window":   ("omega.computer.windows", "minimize_window",
                          ["title", "app"]),
    "maximize_window":   ("omega.computer.windows", "maximize_window",
                          ["title", "app"]),
    "restore_window":    ("omega.computer.windows", "restore_window",
                          ["title", "app"]),
    "focus_window":      ("omega.computer.windows", "focus_window",
                          ["title", "app"]),
    "move_window":       ("omega.computer.windows", "move_window",
                          ["x", "y", "width", "height", "title", "app"]),
    "snap_window":       ("omega.computer.windows", "snap_window",
                          ["where", "title", "app"]),
    "close_window":      ("omega.computer.windows", "close_window",
                          ["title", "app"]),
    "open_path":         ("omega.computer.files", "open_path", ["path"]),
    "reveal_path":       ("omega.computer.files", "reveal_path", ["path"]),
    "create_folder":     ("omega.computer.files", "create_folder",
                          ["path", "name"]),
    "create_file":       ("omega.computer.files", "create_file",
                          ["path", "name", "content"]),
    "rename_path":       ("omega.computer.files", "rename_path",
                          ["old_path", "new_name"]),
    "move_path":         ("omega.computer.files", "move_path", ["src", "dst_dir"]),
    "copy_path":         ("omega.computer.files", "copy_path", ["src", "dst_dir"]),
    "search_files":      ("omega.computer.files", "search_files",
                          ["root", "pattern", "max_results"]),
    "open_settings":     ("omega.computer.system", "open_settings", ["page"]),
    "get_volume":        ("omega.computer.system", "get_volume", []),
    "set_volume_level":  ("omega.computer.system", "set_volume_level", ["level"]),
    "set_muted":         ("omega.computer.system", "set_muted", ["muted"]),
    "take_screenshot":   ("omega.computer.system", "take_screenshot", ["save_dir"]),
    "type_text":         ("omega.computer.keyboard", "type_text", ["text"]),
    "press_hotkey":      ("omega.computer.keyboard", "press_hotkey", ["combo"]),
    "set_clipboard":     ("omega.computer.keyboard", "set_clipboard", ["text"]),
    "paste_clipboard":   ("omega.computer.keyboard", "paste_clipboard", []),
}

# Keys that must never appear in any args (hard invariant)
_FORBIDDEN_ARG_KEYS = {"command", "shell", "cmd", "script", "registry", "reg",
                       "delete", "remove", "del", "rm", "exec", "eval"}


def execute_tool(tool, args, history=None, query="", intent=""):
    """
    Execute one whitelisted tool with whitelisted args.

    Returns the tool result dict, augmented with undo bookkeeping. Records
    to action history. Blocks any tool/arg not in TOOL_TABLE.
    """
    entry = TOOL_TABLE.get(tool)
    if not entry:
        return {"success": False, "error": f"Unknown tool: {tool}",
                "verification": {"blocked": True}, "reversible": False}

    module_name, func_name, allowed_args = entry

    # Hard veto: any forbidden arg key kills the whole call
    if any(k in _FORBIDDEN_ARG_KEYS for k in (args or {})):
        logger.warning(f"Blocked forbidden arg keys in {tool}: {list(args)}")
        return {"success": False, "error": "Blocked: forbidden argument.",
                "verification": {"blocked": True}, "reversible": False}

    # Whitelist args
    clean_args = {k: v for k, v in (args or {}).items() if k in allowed_args}

    import importlib
    try:
        module = importlib.import_module(module_name)
        func = getattr(module, func_name)
    except Exception as e:
        return {"success": False, "error": f"Tool load failed: {e}",
                "verification": {}, "reversible": False}

    started = time.time()
    try:
        result = func(**clean_args)
    except TypeError as e:
        result = {"success": False, "error": f"Bad arguments: {e}",
                  "verification": {}, "reversible": False}
    except Exception as e:
        result = {"success": False, "error": str(e),
                  "verification": {}, "reversible": False}
    elapsed = round((time.time() - started) * 1000)

    result.setdefault("verification", {})
    result.setdefault("reversible", False)
    result["tool"] = tool
    result["ms"] = elapsed

    if history:
        history.record(
            query=query, intent=intent, tool=tool, args=clean_args,
            status="executed" if result.get("success") else "failed",
            verification=result.get("verification", {}),
            reversible=result.get("reversible", False),
            undo_data=result.get("undo_data"),
        )

    logger.info(f"{tool} ({elapsed}ms) -> success={result.get('success')}")
    return result
