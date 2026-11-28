# -*- coding: utf-8 -*-
"""
Tests for Tabler & Windows Native Application Icon Integration.
"""

import os
import sys
import pytest
from fastapi.testclient import TestClient

from omega.computer.icons import (
    resolve_executable_path,
    get_icon_png_bytes,
    get_icon_data_url,
)
from omega.search.service import SearchService
from api.main import app

client = TestClient(app)


from jarvis.config import get

API_KEY = get("api_key", "")
HEADERS = {"X-API-Key": API_KEY}


def test_resolve_executable_path():
    """Verify resolve_executable_path resolves common system and installed tools."""
    # Explorer
    exp = resolve_executable_path("explorer.exe")
    assert exp is not None
    assert os.path.exists(exp)

    # Notepad
    np = resolve_executable_path("notepad.exe")
    assert np is not None
    assert os.path.exists(np)

    # Invalid
    assert resolve_executable_path("") is None
    assert resolve_executable_path("non_existent_binary_xyz_12345.exe") is None


def test_native_icon_extraction_and_caching():
    """Verify native Windows icon extraction returns valid PNG data and caches properly."""
    exp = resolve_executable_path("explorer.exe")
    assert exp is not None

    # First extraction
    png_bytes = get_icon_png_bytes(exp)
    assert png_bytes is not None
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n"), "Extracted bytes must be a valid PNG"

    # Data URL check
    url = get_icon_data_url(exp)
    assert url is not None
    assert url.startswith("data:image/png;base64,")

    # Second call should hit in-memory cache instantaneously (<1ms)
    import time
    t0 = time.time()
    cached_url = get_icon_data_url(exp)
    dt = (time.time() - t0) * 1000
    assert cached_url == url
    assert dt < 5.0, f"Cached retrieval took too long: {dt:.2f}ms"


def test_search_service_includes_icons():
    """Verify SearchService populates icons for applications."""
    svc = SearchService()
    
    # Check built-in apps
    builtins = svc.built_in_apps
    assert len(builtins) > 0
    # Explorer and Notepad should have icons
    for b in builtins:
        if b.get("title") in ("File Explorer", "Notepad") and b.get("path"):
            assert b.get("icon", "").startswith("data:image/png;base64,"), (
                f"Built-in {b.get('title')} must have an icon data URL"
            )

    # Search for an application
    res = svc.search("explorer")
    assert len(res) > 0
    app_results = [r for r in res if r.get("type") == "app"]
    if app_results:
        first_app = app_results[0]
        assert first_app.get("icon", "").startswith("data:image/png;base64,")


def test_api_icon_endpoint():
    """Verify GET /omega/icon returns PNG bytes for valid path and 404 for missing path."""
    exp = resolve_executable_path("explorer.exe")
    assert exp is not None

    resp = client.get(f"/omega/icon?path={exp}", headers=HEADERS)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.content.startswith(b"\x89PNG\r\n\x1a\n")

    # Missing param
    resp_bad = client.get("/omega/icon", headers=HEADERS)
    assert resp_bad.status_code in (400, 422)

    # Not found
    resp_404 = client.get("/omega/icon?path=non_existent_app_abc123.exe", headers=HEADERS)
    assert resp_404.status_code == 404
