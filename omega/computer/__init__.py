"""
Computer Control Layer for Omega Core (safe set only).

Modules:
    applications — open / close / focus / restart apps
    windows      — minimize / maximize / restore / move / resize / focus / close
    files        — open / reveal / create / rename / move / copy / search
    system       — settings deep links, volume/mute, screenshots, run dialog
    keyboard     — type text, press hotkeys, clipboard (foreground-only)
    executor     — uniform execution + verification contract

Permanently excluded by design: file deletion, arbitrary shell commands,
registry modification, process killing of untracked apps, network changes.
"""

CONTRACT = {
    "success": "bool — did the action run",
    "data": "dict — action-specific payload on success",
    "error": "str — human-readable failure reason",
    "verification": "dict — post-action state check",
    "reversible": "bool — whether undo is supported",
}
