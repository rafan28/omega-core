"""Security tests for per-install API key generation, fail-closed auth, and strict CORS."""

import json
import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from jarvis.config import ensure_api_key, get, is_placeholder_api_key


def test_fresh_install_generates_and_persists_random_api_key(tmp_path, monkeypatch):
    monkeypatch.delenv("JARVIS_API_KEY", raising=False)
    monkeypatch.setenv("OMEGA_DATA_DIR", str(tmp_path))

    # Simulate frozen packaged first run inside tmp_path
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"model": "llama3.2", "api_key": ""}), encoding="utf-8")

    with patch("jarvis.paths.is_frozen", return_value=True), \
         patch("jarvis.config.resolve_user_config_path", return_value=str(cfg_path)):
        key1 = ensure_api_key()
        assert key1.startswith("omega_")
        assert len(key1) == 70
        assert not is_placeholder_api_key(key1)

        # Persisted into persistent user config alongside existing fields
        saved = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert saved["api_key"] == key1
        assert saved["model"] == "llama3.2"

        # Subsequent restarts/reads preserve the exact key
        key2 = ensure_api_key()
        assert key2 == key1


def test_existing_custom_api_key_is_never_overwritten(tmp_path, monkeypatch):
    monkeypatch.delenv("JARVIS_API_KEY", raising=False)
    monkeypatch.setenv("OMEGA_DATA_DIR", str(tmp_path))

    cfg_path = tmp_path / "config.json"
    custom = "user-custom-secret-key-987654321"
    cfg_path.write_text(json.dumps({"model": "llama3.2", "api_key": custom}), encoding="utf-8")

    with patch("jarvis.config.resolve_user_config_path", return_value=str(cfg_path)):
        assert ensure_api_key() == custom
        assert json.loads(cfg_path.read_text(encoding="utf-8"))["api_key"] == custom


def test_legacy_placeholder_rotates_without_losing_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("JARVIS_API_KEY", raising=False)
    monkeypatch.setenv("OMEGA_DATA_DIR", str(tmp_path))

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps({
            "model": "qwen2.5",
            "hotkey": "Ctrl+Alt+Space",
            "api_key": "jarvis-dev-key-change-in-production",
        }),
        encoding="utf-8",
    )

    with patch("jarvis.config.resolve_user_config_path", return_value=str(cfg_path)):
        rotated = ensure_api_key()
        assert rotated.startswith("omega_")
        assert rotated != "jarvis-dev-key-change-in-production"
        saved = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert saved["model"] == "qwen2.5"
        assert saved["hotkey"] == "Ctrl+Alt+Space"


def test_middleware_rejects_missing_invalid_and_fail_closed_keys():
    from api.main import app

    client = TestClient(app)
    valid_key = get("api_key", "")
    assert not is_placeholder_api_key(valid_key)

    # Missing key -> 401
    r_missing = client.get("/omega/search", params={"q": ""})
    assert r_missing.status_code == 401

    # Wrong key -> 401
    r_wrong = client.get("/omega/search", params={"q": ""}, headers={"X-API-Key": "jarvis-dev-key-change-in-production"})
    assert r_wrong.status_code == 401

    # Valid key -> 200
    r_ok = client.get("/omega/search", params={"q": ""}, headers={"X-API-Key": valid_key})
    assert r_ok.status_code == 200

    # Even if get("api_key") fails or returns empty/placeholder, middleware fails closed (401)
    with patch("api.middleware.get", return_value=""):
        r_fail_closed = client.get("/omega/search", params={"q": ""}, headers={"X-API-Key": ""})
        assert r_fail_closed.status_code == 401


@pytest.mark.parametrize(
    "origin,should_allow",
    [
        ("http://tauri.localhost", True),
        ("https://tauri.localhost", True),
        ("tauri://localhost", True),
        ("http://localhost:5173", True),
        ("http://127.0.0.1:5173", True),
        ("http://127.0.0.1:8000", True),
        ("http://localhost:8000", True),
        ("https://evil.example", False),
        ("http://localhost:3000", False),
        ("https://google.com", False),
    ],
)
def test_cors_allows_only_verified_origins(origin, should_allow):
    from api.main import app

    client = TestClient(app)
    r = client.options(
        "/omega/search",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-API-Key, Content-Type",
        },
    )
    acao = r.headers.get("access-control-allow-origin")
    if should_allow:
        assert acao == origin
        assert r.headers.get("access-control-allow-credentials") != "true"
    else:
        assert acao is None
        assert r.status_code == 400
