import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch

# We need to mock the heavy components before importing the app
# This prevents loading the embedding model during tests

@pytest.fixture
def client():
    """Create a test client with mocked dependencies."""
    with patch("api.main.ActivityTracker") as mock_tracker, \
         patch("api.main.EmbeddingPipeline") as mock_pipeline, \
         patch("api.main.DailySummarizer") as mock_summarizer, \
         patch("api.main.JarvisScheduler") as mock_scheduler, \
         patch("api.main.PrivacyManager") as mock_privacy, \
         patch("api.middleware.get") as mock_middleware_get:

        mock_tracker.return_value.get_status.return_value = {
            "status": "running",
            "current_app": "Code",
            "current_title": "test.py",
            "current_project": "jarvis-core",
            "seconds_on_window": 60
        }
        mock_pipeline.return_value.embedder.get_index_size.return_value = 10
        mock_middleware_get.return_value = "test-api-key"

        from api.main import app
        with TestClient(app, headers={"X-API-Key": "test-api-key"}) as c:
            yield c


def test_root(client):
    """Root endpoint should return API info."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Jarvis Core API"
    assert data["status"] == "online"


def test_health(client):
    """Health endpoint should return healthy status."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert "components" in data


def test_chat_endpoint(client):
    """Chat endpoint should accept a message and return a reply."""
    with patch("api.routes.chat.get_chat") as mock_get_chat:
        mock_jarvis = MagicMock()
        mock_jarvis.chat.return_value = "Hello! I'm Jarvis."
        mock_jarvis.get_history_token_estimate.return_value = 50
        mock_jarvis.conversation_history = []
        mock_get_chat.return_value = mock_jarvis

        response = client.post("/chat/", json={
            "message": "hello",
            "use_context": False
        })

        assert response.status_code == 200
        data = response.json()
        assert "reply" in data
        assert "token_estimate" in data


def test_chat_requires_message(client):
    """Chat endpoint should reject empty messages."""
    response = client.post("/chat/", json={"message": ""})
    assert response.status_code == 422  # Pydantic validation error


def test_memory_recent(client):
    """Memory recent endpoint should return activity entries."""
    with patch("api.routes.memory.get_memory") as mock_get_mem:
        mock_mem = MagicMock()
        mock_mem.get_recent_activity.return_value = []
        mock_mem.get_activity_count.return_value = 0
        mock_get_mem.return_value = mock_mem

        response = client.get("/memory/recent")
        assert response.status_code == 200
        data = response.json()
        assert "entries" in data
        assert "total" in data
        assert "has_more" in data


def test_invalid_date_returns_400(client):
    """Invalid date format should return 400."""
    response = client.get("/memory/date/not-a-date")
    assert response.status_code == 400


def test_context_endpoint(client):
    """Context endpoint should return context info."""
    with patch("api.routes.context.get_context_builder") as mock_cb:
        mock_builder = MagicMock()
        mock_builder.build_prompt_context.return_value = "Some context"
        mock_cb.return_value = mock_builder

        response = client.get("/context/?q=what+am+I+working+on")
        assert response.status_code == 200
        data = response.json()
        assert "context" in data
        assert "has_context" in data