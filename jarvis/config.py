import json
import os

# Always load config relative to this file's location
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config.json")

def load_config():
    """Load Jarvis configuration from config.json."""
    with open(CONFIG_PATH, "r") as f:
        return json.load(f)

def get(key, default=None):
    """Get a single config value by key."""
    config = load_config()
    return config.get(key, default)