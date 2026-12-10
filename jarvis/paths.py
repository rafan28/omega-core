"""
Authoritative path resolution for Omega Core / Jarvis.

In development (unfrozen and without OMEGA_DATA_DIR), paths resolve inside
the repository root so local testing and pytest work seamlessly.

In packaged/installed builds (PyInstaller frozen or OMEGA_DATA_DIR set),
writable user data (SQLite DB, config, privacy, embeddings) resides in
%APPDATA%\\Omega, logs and icon caches reside in %LOCALAPPDATA%\\Omega\\logs,
and read-only bundled assets reside in sys._MEIPASS.
"""

import os
import shutil
import sys


def is_frozen() -> bool:
    """Return True when running from a PyInstaller/frozen bundle."""
    return bool(getattr(sys, "frozen", False))


def get_app_root() -> str:
    """Return the read-only application bundle root (or repo root in dev)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def get_data_dir() -> str:
    """Return the persistent writable directory for databases, config, and embeddings."""
    env_dir = os.environ.get("OMEGA_DATA_DIR", "").strip()
    if env_dir:
        os.makedirs(env_dir, exist_ok=True)
        return env_dir
    if is_frozen():
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        data_dir = os.path.join(base, "Omega")
        os.makedirs(data_dir, exist_ok=True)
        return data_dir
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def get_log_dir() -> str:
    """Return the persistent writable directory for logs and disk caches (separate from app binaries)."""
    env_dir = os.environ.get("OMEGA_LOG_DIR", "").strip()
    if env_dir:
        os.makedirs(env_dir, exist_ok=True)
        return env_dir
    if is_frozen():
        log_dir = os.path.join(get_data_dir(), "logs")
        os.makedirs(log_dir, exist_ok=True)
        return log_dir
    log_dir = os.path.join(get_app_root(), "logs")
    os.makedirs(log_dir, exist_ok=True)
    return log_dir


def resolve_user_config_path() -> str:
    """
    Resolve persistent config.json path.
    In packaged mode, seeds default config.json into AppData on first launch
    without overwriting existing user settings on subsequent launches/updates.
    """
    data_dir = get_data_dir()
    app_root = get_app_root()
    user_cfg = os.path.join(data_dir, "config.json")
    if data_dir != app_root and not os.path.exists(user_cfg):
        bundled_cfg = os.path.join(app_root, "config.json")
        if os.path.exists(bundled_cfg):
            try:
                os.makedirs(data_dir, exist_ok=True)
                shutil.copy2(bundled_cfg, user_cfg)
            except OSError:
                return bundled_cfg
    return user_cfg


def get_bundled_model_dir(model_name: str = "all-MiniLM-L6-v2") -> str:
    """Return local bundled SentenceTransformer directory if packaged, else empty string."""
    candidate = os.path.join(get_app_root(), "models", model_name)
    if os.path.isdir(candidate):
        return candidate
    return ""
