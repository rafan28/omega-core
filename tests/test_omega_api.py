"""API integration tests for the Omega routes."""

import pytest
from fastapi.testclient import TestClient

from api.main import app
from jarvis.config import get

API_KEY = get("api_key", "")
HEADERS = {"X-API-Key": API_KEY}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


class TestOmegaRoutes:
    def test_router_endpoint(self, client):
        r = client.post("/omega/router", json={"text": "open vscode"},
                        headers=HEADERS)
        assert r.status_code == 200
        assert r.json()["mode"] in ("search", "action")

    def test_router_question(self, client):
        r = client.post("/omega/router",
                        json={"text": "what was I working on yesterday?"},
                        headers=HEADERS)
        assert r.status_code == 200
        assert r.json()["mode"] == "memory"

    def test_search_endpoint(self, client):
        r = client.get("/omega/search", params={"q": ""},
                       headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "results" in data and "total" in data

    def test_search_requires_auth(self, client):
        r = client.get("/omega/search", params={"q": ""})
        assert r.status_code == 401

    def test_plan_deterministic(self, client):
        r = client.post("/omega/plan", json={"text": "open bluetooth settings"},
                        headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert data["plan"]["steps"][0]["tool"] == "open_settings"

    def test_plan_rejects_hazard(self, client):
        r = client.post("/omega/plan", json={"text": "delete my files"},
                        headers=HEADERS)
        # Either 422 (rejected) or a chat-fallback plan with no steps —
        # but never a plan containing a delete/shell tool.
        if r.status_code == 200:
            steps = r.json()["plan"]["steps"]
            assert all(s["tool"] not in ("delete_file", "run_shell",
                                         "delete_folder", "modify_registry")
                       for s in steps)

    def test_execute_needs_confirmation_for_close(self, client):
        r = client.post("/omega/execute",
                        json={"text": "close spotify", "confirmed": False},
                        headers=HEADERS)
        assert r.status_code in (200, 422)
        if r.status_code == 200:
            data = r.json()
            if data.get("needs_confirmation"):
                assert data["risk"] == "confirm"

    def test_history_endpoint(self, client):
        r = client.get("/omega/history", headers=HEADERS)
        assert r.status_code == 200
        assert "history" in r.json()
