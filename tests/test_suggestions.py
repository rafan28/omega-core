"""
Tests for the search suggestion provider and /omega/suggestions endpoint.
"""

import pytest
from unittest.mock import patch, MagicMock
from omega.search.suggestions import (
    SuggestionProvider,
    GoogleSuggestionProvider,
    UnifiedWebSuggestionProvider,
    get_default_suggestion_provider,
)


class TestSuggestionProvider:
    def test_default_provider_is_unified(self):
        provider = get_default_suggestion_provider()
        assert isinstance(provider, SuggestionProvider)
        assert isinstance(provider, UnifiedWebSuggestionProvider)

    def test_short_query_returns_empty_immediately(self):
        provider = GoogleSuggestionProvider()
        # Single char or empty should return [] without any network request
        assert provider.get_suggestions("") == []
        assert provider.get_suggestions(" ") == []
        assert provider.get_suggestions("a") == []
        assert provider.get_suggestions("  x  ") == []

    @patch("httpx.Client")
    def test_parses_google_response(self, mock_client_cls):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [
            "cybersecurity",
            [
                "cybersecurity courses",
                "cybersecurity certifications",
                "cybersecurity roadmap",
                "cybersecurity jobs",
                "cybersecurity projects",
                "cybersecurity salary",
            ],
        ]

        mock_client = MagicMock()
        mock_client.get.return_value = mock_resp
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_cls.return_value = mock_client

        provider = GoogleSuggestionProvider()
        results = provider.get_suggestions("cybersecurity", limit=5)

        assert len(results) == 5
        assert results[0] == "cybersecurity courses"
        assert results[1] == "cybersecurity certifications"
        assert results[4] == "cybersecurity projects"

    @patch("httpx.Client")
    def test_handles_non_200_status_gracefully(self, mock_client_cls):
        mock_resp = MagicMock()
        mock_resp.status_code = 503
        mock_client = MagicMock()
        mock_client.get.return_value = mock_resp
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_cls.return_value = mock_client

        provider = GoogleSuggestionProvider()
        results = provider.get_suggestions("cybersecurity")
        assert results == []

    @patch("httpx.Client")
    def test_handles_network_exception_gracefully(self, mock_client_cls):
        import httpx

        mock_client = MagicMock()
        mock_client.get.side_effect = httpx.ConnectError("Connection refused")
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_cls.return_value = mock_client

        provider = GoogleSuggestionProvider()
        results = provider.get_suggestions("cybersecurity")
        assert results == []

    @patch("httpx.Client")
    def test_deduplicates_case_insensitive(self, mock_client_cls):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [
            "python",
            ["Python tutorial", "python tutorial", "python docs"],
        ]

        mock_client = MagicMock()
        mock_client.get.return_value = mock_resp
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_cls.return_value = mock_client

        provider = GoogleSuggestionProvider()
        results = provider.get_suggestions("python", limit=5)
        assert len(results) == 2
        assert results == ["Python tutorial", "python docs"]

    def test_unified_combines_history_and_google(self):
        provider = UnifiedWebSuggestionProvider()
        provider.browser_history = MagicMock()
        provider.browser_history.query.return_value = [
            {"title": "YouTube", "url": "https://www.youtube.com", "domain": "youtube.com"}
        ]
        provider.google_provider = MagicMock()
        provider.google_provider.get_suggestions.return_value = ["youtube music", "youtube studio"]

        results = provider.get_suggestions("you", limit=5)
        assert len(results) == 3
        assert results[0]["type"] == "history"
        assert results[0]["domain"] == "youtube.com"
        assert results[1]["type"] == "search"
        assert results[1]["query"] == "youtube music"

    def test_unified_empty_query_returns_empty(self):
        provider = UnifiedWebSuggestionProvider()
        results = provider.get_suggestions("", limit=5)
        assert results == []
        results_spaces = provider.get_suggestions("   ", limit=5)
        assert results_spaces == []
