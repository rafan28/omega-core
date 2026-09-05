"""
Configuration loader for Jarvis Core.

Loads settings from config.json with environment variable overrides.
Environment variables use the JARVIS_ prefix (e.g., JARVIS_API_KEY).
A .env file in the project root is loaded automatically via python-dotenv.
"""

import json
import os
from dotenv import load_dotenv

# Load .env file from project root
_ENV_PATH = os.path.join(os.path.dirname(__file__), "..", ".env")
load_dotenv(_ENV_PATH)

# Always load config relative to this file's location
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config.json")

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
    """Load Jarvis configuration from config.json."""
    with open(CONFIG_PATH, "r") as f:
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