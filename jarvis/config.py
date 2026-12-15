"""
Configuration loader for Jarvis Core.

Loads settings from config.json with environment variable overrides.
Environment variables use the JARVIS_ prefix (e.g., JARVIS_API_KEY).
A .env file in the project root is loaded automatically via python-dotenv.
"""

import json
import os
import secrets
import tempfile
import threading
from dotenv import load_dotenv
from jarvis.paths import get_app_root, get_data_dir, resolve_user_config_path

# Load .env file from user data dir or app root
_DATA_ENV = os.path.join(get_data_dir(), ".env")
_ROOT_ENV = os.path.join(get_app_root(), ".env")
load_dotenv(_DATA_ENV if os.path.exists(_DATA_ENV) else _ROOT_ENV)

# Persistent config path (AppData in installed builds, repo root in dev)
CONFIG_PATH = resolve_user_config_path()

INSECURE_DEFAULT_API_KEYS = frozenset({
    "",
    "jarvis-dev-key-change-in-production",
    "your-secure-api-key-here",
})

_api_key_lock = threading.Lock()

# Keys that should be treated as integers when read from env vars
_INT_KEYS = {
    "max_context_tokens", "tracker_poll_interval",
    "embed_sync_interval_minutes", "summary_hour", "summary_minute",
    "max_recent_activity", "search_top_k", "requests_per_minute",
    "memory_retention_days",
}

# Keys that should be treated as booleans when read from env vars
_BOOL_KEYS = {"auto_cleanup"}


def is_placeholder_api_key(value) -> bool:
    """Return True if value is missing, empty, or a known static placeholder."""
    return not isinstance(value, str) or value.strip() in INSECURE_DEFAULT_API_KEYS


def generate_secure_api_key() -> str:
    """Generate a cryptographically random 256-bit API key."""
    return f"omega_{secrets.token_hex(32)}"


def _persistent_user_config_path() -> str:
    """
    Return per-user persistent config path (%APPDATA%\\Omega\\config.json or $OMEGA_DATA_DIR/config.json).
    Keeping generated dev/install secrets here avoids modifying tracked repo config.json.
    """
    env_dir = os.environ.get("OMEGA_DATA_DIR", "").strip()
    if env_dir:
        os.makedirs(env_dir, exist_ok=True)
        return os.path.join(env_dir, "config.json")
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    data_dir = os.path.join(base, "Omega")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "config.json")


def _read_json_dict(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_json_atomic(path: str, data: dict) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".cfg_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def load_config():
    """Load Jarvis configuration from persistent config.json."""
    path = resolve_user_config_path()
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def ensure_api_key() -> str:
    """
    Resolve or generate the per-install cryptographic API key without overwriting user keys.
    Priority: JARVIS_API_KEY env -> active config.json -> %APPDATA%/Omega/config.json -> generate & persist.
    """
    env_key = os.environ.get("JARVIS_API_KEY")
    if not is_placeholder_api_key(env_key):
        return env_key.strip()

    try:
        active_cfg = load_config()
    except Exception:
        active_cfg = {}

    if not is_placeholder_api_key(active_cfg.get("api_key")):
        return active_cfg["api_key"].strip()

    user_cfg_path = _persistent_user_config_path()
    user_cfg = _read_json_dict(user_cfg_path)
    if not is_placeholder_api_key(user_cfg.get("api_key")):
        return user_cfg["api_key"].strip()

    with _api_key_lock:
        # Double-check after acquiring lock
        user_cfg = _read_json_dict(user_cfg_path)
        if not is_placeholder_api_key(user_cfg.get("api_key")):
            return user_cfg["api_key"].strip()

        new_key = generate_secure_api_key()
        merged = dict(active_cfg) if isinstance(active_cfg, dict) else {}
        merged.update(user_cfg)
        merged["api_key"] = new_key
        _write_json_atomic(user_cfg_path, merged)
        return new_key


def get(key, default=None):
    """
    Get a single config value by key.

    Priority order:
    1. Environment variable (JARVIS_<KEY> in uppercase)
    2. config.json value
    3. Provided default (or auto-generated per-install api_key when key == 'api_key')
    """
    # Check environment variable first
    env_key = f"JARVIS_{key.upper()}"
    env_value = os.environ.get(env_key)

    if env_value is not None and env_value != "":
        if key == "api_key" and is_placeholder_api_key(env_value):
            return ensure_api_key()
        # Type-cast based on known key types
        if key in _INT_KEYS:
            try:
                return int(env_value)
            except ValueError:
                pass
        elif key in _BOOL_KEYS:
            return env_value.lower() in ("true", "1", "yes")
        return env_value

    # Fall back to config.json
    config = load_config()
    if key == "api_key":
        val = config.get("api_key")
        if not is_placeholder_api_key(val):
            return val.strip()
        return ensure_api_key()
    return config.get(key, default)