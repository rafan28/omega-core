"""
Configuration loader for Jarvis Core.

Loads settings from config.json with environment variable overrides.
Environment variables use the JARVIS_ prefix (e.g., JARVIS_API_KEY).
A .env file in the project root is loaded automatically via python-dotenv.
"""

import json
import os
from dotenv import load_dotenv
from jarvis.paths import get_app_root, get_data_dir, resolve_user_config_path

# Load .env file from user data dir or app root
_DATA_ENV = os.path.join(get_data_dir(), ".env")
_ROOT_ENV = os.path.join(get_app_root(), ".env")
load_dotenv(_DATA_ENV if os.path.exists(_DATA_ENV) else _ROOT_ENV)

# Persistent config path (AppData in installed builds, repo root in dev)
CONFIG_PATH = resolve_user_config_path()

# Keys that should be treated as integers when read from env vars
_INT_KEYS = {
    "max_context_tokens", "tracker_poll_interval",
    "embed_sync_interval_minutes", "summary_hour", "summary_minute",
    "max_recent_activity", "search_top_k", "requests_per_minute",
    "memory_retention_days",
}

# Keys that should be treated as booleans when read from env vars
_BOOL_KEYS = {"auto_cleanup"}


def load_config():
    """Load Jarvis configuration from persistent config.json."""
    path = resolve_user_config_path()
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def get(key, default=None):
    """
    Get a single config value by key.

    Priority order:
    1. Environment variable (JARVIS_<KEY> in uppercase)
    2. config.json value
    3. Provided default

    Args:
        key: Configuration key name (e.g., 'api_key', 'model').
        default: Fallback value if not found anywhere.

    Returns:
        The configuration value.
    """
    # Check environment variable first
    env_key = f"JARVIS_{key.upper()}"
    env_value = os.environ.get(env_key)

    if env_value is not None:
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
    return config.get(key, default)