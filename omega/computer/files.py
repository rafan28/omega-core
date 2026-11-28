"""
File Controller for Omega Core (safe set only).

open / reveal / create / rename / move / copy / search.
Deletion is permanently excluded — not implemented, not planned.
Returns undo_data for rename/move/copy so history.undo can reverse them.
"""

import os
import shutil
import subprocess
from datetime import datetime

from jarvis.logger import setup_logger

logger = setup_logger("omega.files")

# Known user folders for "open my downloads" style commands
USER_FOLDERS = {
    "downloads": os.path.join(os.path.expanduser("~"), "Downloads"),
    "documents": os.path.join(os.path.expanduser("~"), "Documents"),
    "desktop": os.path.join(os.path.expanduser("~"), "Desktop"),
    "pictures": os.path.join(os.path.expanduser("~"), "Pictures"),
    "music": os.path.join(os.path.expanduser("~"), "Music"),
    "videos": os.path.join(os.path.expanduser("~"), "Videos"),
}


def open_path(path):
    """Open a file or folder with its default application."""
    if not path:
        return {"success": False, "error": "No path provided", "reversible": False}
    clean_path = str(path).strip().strip('"\'')
    norm = os.path.normpath(os.path.expanduser(clean_path))

    # If target is a .lnk shortcut, resolve its real target
    if norm.lower().endswith(".lnk"):
        try:
            from omega.search.service import _resolve_lnk
            info = _resolve_lnk(norm)
            if info and info.get("target") and os.path.exists(info["target"]):
                norm = os.path.normpath(info["target"])
        except Exception:
            pass

    if not os.path.exists(norm):
        return {"success": False, "error": f"Path not found: {norm}", "reversible": False}
    try:
        os.startfile(norm)
        logger.info(f"Opened path: {norm}")
        return {
            "success": True, "data": {"path": norm},
            "verification": {"exists": True, "verified": True}, "reversible": False,
        }
    except Exception as e:
        logger.error(f"Failed to open path {norm}: {e}")
        return {"success": False, "error": str(e), "reversible": False}


def reveal_path(path):
    """Show a file/folder in File Explorer with it selected."""
    if not path or not os.path.exists(path):
        return {"success": False, "error": f"Path not found: {path}", "reversible": False}
    try:
        subprocess.Popen(f'explorer /select,"{os.path.abspath(path)}"')
        return {"success": True, "data": {"path": path},
                "verification": {"verified": True}, "reversible": False}
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def create_folder(path, name=None):
    """Create a folder; parents created as needed. Fails if it already exists."""
    target = os.path.join(path, name) if name else path
    if os.path.exists(target):
        return {"success": False, "error": f"Already exists: {target}", "reversible": False}
    try:
        os.makedirs(target)
        logger.info(f"Created folder: {target}")
        return {
            "success": True, "data": {"path": target},
            "verification": {"exists": os.path.isdir(target), "verified": True},
            "reversible": True,
            "undo_data": {"kind": "create_folder", "path": target},
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def create_file(path, name, content=""):
    """Create a text file. Refuses to overwrite existing files."""
    target = os.path.join(path, name)
    if os.path.exists(target):
        return {"success": False, "error": f"Already exists: {target}", "reversible": False}
    try:
        with open(target, "w", encoding="utf-8") as f:
            f.write(content)
        logger.info(f"Created file: {target}")
        return {
            "success": True, "data": {"path": target},
            "verification": {"exists": os.path.isfile(target), "verified": True},
            "reversible": True,
            "undo_data": {"kind": "create_file", "path": target},
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def rename_path(old_path, new_name):
    """Rename a file/folder in place. Returns undo info."""
    if not os.path.exists(old_path):
        return {"success": False, "error": f"Path not found: {old_path}", "reversible": False}
    new_path = os.path.join(os.path.dirname(old_path), new_name)
    if os.path.exists(new_path):
        return {"success": False, "error": f"Target exists: {new_path}", "reversible": False}
    try:
        os.rename(old_path, new_path)
        return {
            "success": True, "data": {"old": old_path, "new": new_path},
            "verification": {"exists": os.path.exists(new_path), "verified": True},
            "reversible": True,
            "undo_data": {"kind": "rename", "original_path": old_path, "new_path": new_path},
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def move_path(src, dst_dir):
    """Move a file/folder into dst_dir. Returns undo info."""
    if not os.path.exists(src):
        return {"success": False, "error": f"Path not found: {src}", "reversible": False}
    dst = os.path.join(dst_dir, os.path.basename(src))
    if os.path.exists(dst):
        return {"success": False, "error": f"Target exists: {dst}", "reversible": False}
    try:
        shutil.move(src, dst)
        return {
            "success": True, "data": {"from": src, "to": dst},
            "verification": {"exists": os.path.exists(dst), "verified": True},
            "reversible": True,
            "undo_data": {"kind": "move", "original_path": src, "new_path": dst},
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def copy_path(src, dst_dir):
    """Copy a file/folder into dst_dir. Undo removes the copy."""
    if not os.path.exists(src):
        return {"success": False, "error": f"Path not found: {src}", "reversible": False}
    dst = os.path.join(dst_dir, os.path.basename(src))
    if os.path.exists(dst):
        return {"success": False, "error": f"Target exists: {dst}", "reversible": False}
    try:
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
        return {
            "success": True, "data": {"from": src, "to": dst},
            "verification": {"exists": os.path.exists(dst), "verified": True},
            "reversible": True,
            "undo_data": {"kind": "copy", "copy_path": dst},
        }
    except Exception as e:
        return {"success": False, "error": str(e), "reversible": False}


def search_files(root, pattern, max_results=25):
    """
    Filename substring search under root, skipping huge/noise directories.
    Returns [{path, name, dir, size_kb, modified}] sorted by modification time.
    """
    results = []
    root = os.path.abspath(os.path.expanduser(root))
    if not os.path.isdir(root):
        return []
    pat = pattern.lower()
    skip = {
        "node_modules", ".git", "__pycache__", "venv", ".venv",
        "AppData", "$Recycle.Bin", "Windows", "Program Files",
        "Program Files (x86)", "ProgramData",
    }
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in skip and not d.startswith(".")]
            if len(results) >= max_results:
                break
            for f in filenames:
                if pat in f.lower():
                    p = os.path.join(dirpath, f)
                    try:
                        st = os.stat(p)
                        results.append({
                            "path": p, "name": f, "dir": dirpath,
                            "size_kb": round(st.st_size / 1024, 1),
                            "modified": datetime.fromtimestamp(st.st_mtime).isoformat(),
                        })
                    except OSError:
                        continue
                    if len(results) >= max_results:
                        break
    except Exception as e:
        logger.warning(f"File search error under {root}: {e}")
    results.sort(key=lambda x: x["modified"], reverse=True)
    return results
