import pytest
import tempfile
import os
import shutil
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

@pytest.fixture(scope="module")
def test_client():
    """
    Create a test client with real components but temporary storage.
    Patches heavy components (tracker, scheduler) that aren't needed for API tests.
    """
    # Create temp directory for test data
    temp_dir = tempfile.mkdtemp()
    temp_db = os.path.join(temp_dir, "test_memory.db")
    temp_embeddings = os.path.join(temp_dir, "embeddings")
    temp_privacy = os.path.join(temp_dir, "test_privacy.json")

    with patch("api.main.ActivityTracker") as mock_tracker, \
         patch("api.main.JarvisScheduler") as mock_scheduler, \
         patch("jarvis.embedder.EMBEDDINGS_DIR", temp_embeddings), \
         patch("jarvis.memory.DB_PATH", temp_db), \
         patch("jarvis.privacy.PRIVACY_PATH", temp_privacy):

        mock_tracker.return_value.get_status.return_value = {
            "status": "running",
            "current_app": "Code",
            "current_title": "test.py - jarvis-core",
            "current_project": "jarvis-core",
            "seconds_on_window": 120
        }
        mock_tracker.return_value.start.return_value = None
        mock_tracker.return_value.stop.return_value = None
        mock_scheduler.return_value.start.return_value = None
        mock_scheduler.return_value.stop.return_value = None
        mock_scheduler.return_value.schedule_daily_summary.return_value = None
        mock_scheduler.return_value.schedule_embed_sync.return_value = None

        from api.main import app
        with TestClient(app) as client:
            yield client

    # Cleanup temp files
    shutil.rmtree(temp_dir, ignore_errors=True)


from jarvis.config import get

HEADERS = {"X-API-Key": get("api_key", "")}


class TestRootEndpoints:
    def test_root(self, test_client):
        r = test_client.get("/")
        assert r.status_code == 200
        data = r.json()
        assert data["name"] == "Jarvis Core API"
        assert data["status"] == "online"

    def test_health(self, test_client):
        r = test_client.get("/health")
        assert r.status_code == 200
        assert "status" in r.json()
        assert "components" in r.json()


class TestChatEndpoints:
    def test_chat_requires_auth(self, test_client):
        """Requests with wrong API key should be rejected."""
        r = test_client.post(
            "/chat/",
            json={"message": "hello"},
            headers={"X-API-Key": "wrong-key"}
        )
        assert r.status_code == 401

    def test_chat_empty_message_rejected(self, test_client):
        """Empty messages should fail validation."""
        r = test_client.post(
            "/chat/",
            json={"message": ""},
            headers=HEADERS
        )
        assert r.status_code == 422

    def test_chat_returns_reply(self, test_client):
        """Valid chat request should return a reply."""
        with patch("api.routes.chat.get_chat") as mock_get_chat:
            mock_jarvis = MagicMock()
            mock_jarvis.chat.return_value = "I am Jarvis."
            mock_jarvis.get_history_token_estimate.return_value = 50
            mock_jarvis.conversation_history = []
            mock_get_chat.return_value = mock_jarvis

            r = test_client.post(
                "/chat/",
                json={"message": "hello", "use_context": False},
                headers=HEADERS
            )
            assert r.status_code == 200
            data = r.json()
            assert "reply" in data
            assert data["reply"] == "I am Jarvis."
            assert "token_estimate" in data
            assert "context_used" in data

    def test_get_history(self, test_client):
        r = test_client.get("/chat/history", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "history" in data
        assert "length" in data

    def test_clear_history(self, test_client):
        r = test_client.delete("/chat/history", headers=HEADERS)
        assert r.status_code == 200
        assert "message" in r.json()

    def test_chat_status(self, test_client):
        r = test_client.get("/chat/status", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "model" in data
        assert "history_length" in data


class TestMemoryEndpoints:
    def test_get_recent_empty(self, test_client):
        """Recent activity should return empty list on fresh db."""
        r = test_client.get("/memory/recent", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "entries" in data
        assert "total" in data
        assert "has_more" in data
        assert data["total"] == 0

    def test_get_recent_with_pagination(self, test_client):
        r = test_client.get(
            "/memory/recent?limit=5&offset=0",
            headers=HEADERS
        )
        assert r.status_code == 200

    def test_get_today(self, test_client):
        r = test_client.get("/memory/today", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "date" in data
        assert "stats" in data

    def test_get_date_valid(self, test_client):
        r = test_client.get("/memory/date/2025-01-15", headers=HEADERS)
        assert r.status_code == 200

    def test_get_date_invalid(self, test_client):
        r = test_client.get("/memory/date/not-a-date", headers=HEADERS)
        assert r.status_code == 400

    def test_get_stats(self, test_client):
        r = test_client.get("/memory/stats", headers=HEADERS)
        assert r.status_code == 200

    def test_get_projects_empty(self, test_client):
        r = test_client.get("/memory/projects", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "projects" in data
        assert data["total"] == 0

    def test_get_project_not_found(self, test_client):
        r = test_client.get("/memory/projects/nonexistent", headers=HEADERS)
        assert r.status_code == 404

    def test_embed_endpoint(self, test_client):
        r = test_client.post(
            "/memory/embed",
            json={"limit": 10},
            headers=HEADERS
        )
        assert r.status_code == 200
        data = r.json()
        assert "embedded" in data
        assert "index_size" in data

    def test_search_empty_index(self, test_client):
        """Search with empty index should return 404."""
        r = test_client.get(
            "/memory/search?q=coding",
            headers=HEADERS
        )
        assert r.status_code == 404

    def test_get_summaries(self, test_client):
        r = test_client.get("/memory/summaries", headers=HEADERS)
        assert r.status_code == 200


class TestContextEndpoints:
    def test_get_context(self, test_client):
        r = test_client.get("/context/", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "context" in data
        assert "has_context" in data

    def test_get_context_with_query(self, test_client):
        r = test_client.get(
            "/context/?q=what+am+I+working+on",
            headers=HEADERS
        )
        assert r.status_code == 200

    def test_get_status(self, test_client):
        r = test_client.get("/context/status", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "tracker" in data
        assert "system" in data

    def test_get_week_overview(self, test_client):
        r = test_client.get("/context/week", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "week_overview" in data
        assert "has_summaries" in data


class TestPrivacyEndpoints:
    """Integration tests for privacy API endpoints."""

    def test_get_privacy_settings(self, test_client):
        """GET /privacy/settings should return current settings."""
        r = test_client.get("/privacy/settings", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "excluded_apps" in data
        assert "excluded_title_keywords" in data

    def test_exclude_app(self, test_client):
        """POST /privacy/exclude-app should add app to exclusion list."""
        r = test_client.post(
            "/privacy/exclude-app",
            json={"app_name": "TestApp"},
            headers=HEADERS,
        )
        assert r.status_code == 200
        assert r.json()["success"] is True

    def test_exclude_app_duplicate(self, test_client):
        """Excluding an already-excluded app should return 409."""
        # First exclude
        test_client.post(
            "/privacy/exclude-app",
            json={"app_name": "DuplicateApp"},
            headers=HEADERS,
        )
        # Second exclude — should fail
        r = test_client.post(
            "/privacy/exclude-app",
            json={"app_name": "DuplicateApp"},
            headers=HEADERS,
        )
        assert r.status_code == 409

    def test_include_app(self, test_client):
        """DELETE /privacy/exclude-app/{name} should remove from exclusion."""
        # First exclude, then include
        test_client.post(
            "/privacy/exclude-app",
            json={"app_name": "RemoveMe"},
            headers=HEADERS,
        )
        r = test_client.delete(
            "/privacy/exclude-app/RemoveMe",
            headers=HEADERS,
        )
        assert r.status_code == 200
        assert r.json()["success"] is True

    def test_include_app_not_found(self, test_client):
        """Including a non-excluded app should return 404."""
        r = test_client.delete(
            "/privacy/exclude-app/NeverExcluded",
            headers=HEADERS,
        )
        assert r.status_code == 404

    def test_add_keyword(self, test_client):
        """POST /privacy/keyword should add a redaction keyword."""
        r = test_client.post(
            "/privacy/keyword",
            json={"keyword": "secret"},
            headers=HEADERS,
        )
        assert r.status_code == 200
        assert r.json()["success"] is True

    def test_add_keyword_duplicate(self, test_client):
        """Adding a duplicate keyword should return 409."""
        test_client.post(
            "/privacy/keyword",
            json={"keyword": "duplicate_kw"},
            headers=HEADERS,
        )
        r = test_client.post(
            "/privacy/keyword",
            json={"keyword": "duplicate_kw"},
            headers=HEADERS,
        )
        assert r.status_code == 409

    def test_remove_keyword(self, test_client):
        """DELETE /privacy/keyword/{keyword} should remove the keyword."""
        test_client.post(
            "/privacy/keyword",
            json={"keyword": "removable"},
            headers=HEADERS,
        )
        r = test_client.delete(
            "/privacy/keyword/removable",
            headers=HEADERS,
        )
        assert r.status_code == 200
        assert r.json()["success"] is True

    def test_remove_keyword_not_found(self, test_client):
        """Removing a non-existent keyword should return 404."""
        r = test_client.delete(
            "/privacy/keyword/nonexistent",
            headers=HEADERS,
        )
        assert r.status_code == 404


class TestRetentionEndpoints:
    """Integration tests for retention API endpoints."""

    def test_retention_status(self, test_client):
        """GET /retention/status should return config info."""
        r = test_client.get("/retention/status", headers=HEADERS)
        assert r.status_code == 200
        data = r.json()
        assert "retention_days" in data
        assert "memory_has_embedder" in data

    def test_cleanup_dry_run(self, test_client):
        """POST /retention/cleanup with dry_run=True should not delete data."""
        r = test_client.post(
            "/retention/cleanup",
            json={"dry_run": True},
            headers=HEADERS,
        )
        assert r.status_code == 200
        data = r.json()
        assert data["dry_run"] is True
        assert "cutoff_date" in data

    def test_cleanup_real_run(self, test_client):
        """POST /retention/cleanup with dry_run=False should run cleanup."""
        r = test_client.post(
            "/retention/cleanup",
            json={"dry_run": False},
            headers=HEADERS,
        )
        assert r.status_code == 200
        data = r.json()
        assert data["dry_run"] is False
        assert "activity_deleted" in data