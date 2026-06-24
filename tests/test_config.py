import pytest
import json
import os
from jarvis.config import load_config, get

def test_load_config_returns_dict():
    """Config should load as a dictionary."""
    config = load_config()
    assert isinstance(config, dict)

def test_config_has_required_keys():
    """Config must have the keys Jarvis depends on."""
    config = load_config()
    assert "model" in config
    assert "system_prompt" in config
    assert "max_context_tokens" in config

def test_get_returns_correct_value():
    """get() should return the value for a valid key."""
    model = get("model")
    assert model is not None
    assert isinstance(model, str)

def test_get_returns_default_for_missing_key():
    """get() should return the default when key doesn't exist."""
    result = get("nonexistent_key", "my_default")
    assert result == "my_default"

def test_get_returns_none_for_missing_key_no_default():
    """get() with no default should return None for missing keys."""
    result = get("nonexistent_key")
    assert result is None