"""
Tests for the IntentClassifier.

Tests intent classification logic including JSON parsing,
tool routing, and fallback behavior on failures.
"""

import pytest
import json
from unittest.mock import patch, MagicMock
from jarvis.intent import IntentClassifier, AVAILABLE_TOOLS


class TestIntentClassifier:
    """Tests for IntentClassifier."""

    def setup_method(self):
        """Create a fresh classifier for each test."""
        self.classifier = IntentClassifier()

    def _mock_ollama_response(self, content):
        """Helper to create a mock Ollama response."""
        return {"message": {"content": content}}

    @patch("jarvis.intent.ollama.chat")
    def test_classify_chat(self, mock_chat):
        """Normal conversation should classify as 'chat'."""
        mock_chat.return_value = self._mock_ollama_response(
            '{"tool": "chat", "arguments": {}}'
        )
        result = self.classifier.classify("what's the weather like?")
        assert result["tool"] == "chat"
        assert result["arguments"] == {}

    @patch("jarvis.intent.ollama.chat")
    def test_classify_resume_project(self, mock_chat):
        """'Resume X' should classify as resume_project."""
        mock_chat.return_value = self._mock_ollama_response(
            '{"tool": "resume_project", "arguments": {"project_name": "jarvis-core"}}'
        )
        result = self.classifier.classify("resume jarvis-core")
        assert result["tool"] == "resume_project"
        assert result["arguments"]["project_name"] == "jarvis-core"

    @patch("jarvis.intent.ollama.chat")
    def test_classify_system_info(self, mock_chat):
        """System performance questions should classify as get_system_info."""
        mock_chat.return_value = self._mock_ollama_response(
            '{"tool": "get_system_info", "arguments": {}}'
        )
        result = self.classifier.classify("why is my PC slow?")
        assert result["tool"] == "get_system_info"

    @patch("jarvis.intent.ollama.chat")
    def test_classify_open_application(self, mock_chat):
        """Open app requests should classify as open_application."""
        mock_chat.return_value = self._mock_ollama_response(
            '{"tool": "open_application", "arguments": {"app_name": "notepad"}}'
        )
        result = self.classifier.classify("open notepad")
        assert result["tool"] == "open_application"
        assert result["arguments"]["app_name"] == "notepad"

    @patch("jarvis.intent.ollama.chat")
    def test_classify_launch_workspace(self, mock_chat):
        """Workspace launch should classify correctly."""
        mock_chat.return_value = self._mock_ollama_response(
            '{"tool": "launch_workspace", "arguments": {"name": "coding"}}'
        )
        result = self.classifier.classify(
            "start coding mode",
            available_workspaces=["coding", "gaming"]
        )
        assert result["tool"] == "launch_workspace"

    @patch("jarvis.intent.ollama.chat")
    def test_fallback_on_invalid_json(self, mock_chat):
        """Invalid JSON should fall back to chat."""
        mock_chat.return_value = self._mock_ollama_response(
            "I'm not sure what to do"
        )
        result = self.classifier.classify("do something")
        assert result["tool"] == "chat"
        assert result["arguments"] == {}

    @patch("jarvis.intent.ollama.chat")
    def test_fallback_on_unknown_tool(self, mock_chat):
        """Unknown tool name should fall back to chat."""
        mock_chat.return_value = self._mock_ollama_response(
            '{"tool": "unknown_tool", "arguments": {}}'
        )
        result = self.classifier.classify("do something weird")
        assert result["tool"] == "chat"

    @patch("jarvis.intent.ollama.chat")
    def test_fallback_on_exception(self, mock_chat):
        """LLM exceptions should fall back to chat."""
        mock_chat.side_effect = Exception("Connection refused")
        result = self.classifier.classify("hello")
        assert result["tool"] == "chat"
        assert result["arguments"] == {}

    @patch("jarvis.intent.ollama.chat")
    def test_parse_json_in_code_block(self, mock_chat):
        """JSON wrapped in markdown code block should be parsed."""
        mock_chat.return_value = self._mock_ollama_response(
            '```json\n{"tool": "get_system_info", "arguments": {}}\n```'
        )
        result = self.classifier.classify("check CPU usage")
        assert result["tool"] == "get_system_info"

    @patch("jarvis.intent.ollama.chat")
    def test_parse_json_with_extra_text(self, mock_chat):
        """JSON embedded in extra text should be extracted."""
        mock_chat.return_value = self._mock_ollama_response(
            'Here is the result: {"tool": "chat", "arguments": {}} - done'
        )
        result = self.classifier.classify("hello")
        assert result["tool"] == "chat"

    def test_all_tools_in_list(self):
        """Verify all expected tools are in AVAILABLE_TOOLS."""
        expected = [
            "launch_workspace", "create_workspace", "capture_snapshot",
            "restore_snapshot", "open_application", "open_file",
            "open_url", "get_system_info", "resume_project", "chat",
        ]
        for tool in expected:
            assert tool in AVAILABLE_TOOLS
