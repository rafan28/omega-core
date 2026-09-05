"""
Tests for MemoryRetention.

Tests the cleanup of old activity entries and FAISS index rebuilding.
"""

import pytest
from unittest.mock import patch, MagicMock, PropertyMock
from jarvis.retention import MemoryRetention


class TestMemoryRetention:
    """Tests for MemoryRetention."""

    def setup_method(self):
        """Create retention with mocked dependencies."""
        self.mock_memory = MagicMock()
        self.mock_embedder = MagicMock()
        self.retention = MemoryRetention(
            memory=self.mock_memory,
            embedder=self.mock_embedder,
        )

    def test_dry_run_returns_stats(self):
        """Dry run should report what would be deleted without deleting."""
        self.mock_memory.get_old_activity.return_value = [
            {"id": 1, "timestamp": "2026-01-01"},
            {"id": 2, "timestamp": "2026-01-02"},
            {"id": 3, "timestamp": "2026-01-03"},
        ]

        stats = self.retention.run_cleanup(dry_run=True)

        assert stats["dry_run"] is True
        assert stats["activity_to_delete"] == 3
        # Should NOT call delete
        self.mock_memory.delete_old_activity.assert_not_called()

    def test_cleanup_deletes_old_activity(self):
        """Cleanup should delete old activity entries."""
        self.mock_memory.get_old_activity.return_value = [
            {"id": 1, "timestamp": "2026-01-01"},
            {"id": 2, "timestamp": "2026-01-02"},
        ]
        self.mock_memory.delete_old_activity.return_value = 2
        self.mock_memory.delete_old_summaries.return_value = 0
        self.mock_embedder.metadata = []
        self.mock_embedder.faiss_index = MagicMock()
        self.mock_embedder.faiss_index.ntotal = 0

        stats = self.retention.run_cleanup(dry_run=False)

        assert stats["activity_deleted"] == 2
        self.mock_memory.delete_old_activity.assert_called_once()

    def test_cleanup_no_old_entries(self):
        """Cleanup with no old entries should be a no-op."""
        self.mock_memory.get_old_activity.return_value = []
        self.mock_memory.delete_old_summaries.return_value = 0

        stats = self.retention.run_cleanup(dry_run=False)

        assert stats["activity_deleted"] == 0
        assert stats["vectors_removed"] == 0

    def test_cleanup_deletes_old_summaries(self):
        """Summaries older than 1 year should be cleaned up."""
        self.mock_memory.get_old_activity.return_value = []
        self.mock_memory.delete_old_summaries.return_value = 5

        stats = self.retention.run_cleanup(dry_run=False)

        assert stats["summaries_deleted"] == 5

    def test_faiss_cleanup_no_embedder(self):
        """FAISS cleanup should handle missing embedder gracefully."""
        retention_no_embedder = MemoryRetention(
            memory=self.mock_memory, embedder=None
        )
        result = retention_no_embedder._cleanup_faiss_vectors([1, 2, 3])
        assert result == 0

    def test_retention_days_from_config(self):
        """Retention days should come from config."""
        with patch("jarvis.retention.get", return_value=60):
            retention = MemoryRetention()
            assert retention.retention_days == 60
