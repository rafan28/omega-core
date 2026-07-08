import pytest
import tempfile
import os
from unittest.mock import MagicMock, patch
from jarvis.summarizer import DailySummarizer

@pytest.fixture
def summarizer():
    s = DailySummarizer()
    # Use temp database
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name
    s.memory.db_path = temp_db
    s.memory._init_db()
    yield s
    os.unlink(temp_db)

def test_summarize_day_no_activity(summarizer):
    """Should return None if no activity exists for that date."""
    result = summarizer.summarize_day("2020-01-01")
    assert result is None

def test_summarize_day_returns_existing(summarizer):
    """Should return existing summary without calling LLM again."""
    summarizer.memory.save_session_summary("2025-01-15", "Worked on Jarvis.", 3600)
    result = summarizer.summarize_day("2025-01-15")
    assert result == "Worked on Jarvis."

def test_get_recent_summaries_empty(summarizer):
    """Should return empty list if no summaries exist."""
    results = summarizer.get_recent_summaries(7)
    assert results == []

def test_get_week_overview_none_when_empty(summarizer):
    """Should return None if no summaries exist."""
    result = summarizer.get_week_overview()
    assert result is None