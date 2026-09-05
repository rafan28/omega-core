"""
Tests for PrivacyManager.

Tests app exclusion, title redaction, and settings persistence.
"""

import pytest
import json
import os
import tempfile
from unittest.mock import patch
from jarvis.privacy import PrivacyManager, DEFAULT_SETTINGS


class TestPrivacyManager:
    """Tests for PrivacyManager."""

    def setup_method(self):
        """Create a PrivacyManager with a temporary config file."""
        self.temp_dir = tempfile.mkdtemp()
        self.privacy_path = os.path.join(self.temp_dir, "privacy.json")

        with patch("jarvis.privacy.PRIVACY_PATH", self.privacy_path):
            self.manager = PrivacyManager()
            self.manager.privacy_path = self.privacy_path

    def teardown_method(self):
        """Clean up temp files."""
        if os.path.exists(self.privacy_path):
            os.remove(self.privacy_path)
        os.rmdir(self.temp_dir)

    def test_default_settings_created(self):
        """First run should create default privacy settings."""
        assert "1Password" in self.manager.settings["excluded_apps"]
        assert "password" in self.manager.settings["excluded_title_keywords"]

    def test_should_track_normal_app(self):
        """Normal apps should be tracked without redaction."""
        should_log, redacted = self.manager.should_track("Code", "main.py - jarvis-core")
        assert should_log is True
        assert redacted is None

    def test_should_not_track_excluded_app(self):
        """Excluded apps should not be tracked."""
        should_log, redacted = self.manager.should_track("1Password", "Vault")
        assert should_log is False

    def test_excluded_app_case_insensitive(self):
        """App exclusion should be case-insensitive."""
        should_log, _ = self.manager.should_track("1password", "Login")
        assert should_log is False

    def test_title_redaction(self):
        """Titles containing excluded keywords should be redacted."""
        should_log, redacted = self.manager.should_track(
            "Chrome", "Reset Password - Gmail"
        )
        assert should_log is True
        assert redacted == "[REDACTED]"

    def test_title_redaction_case_insensitive(self):
        """Keyword matching should be case-insensitive."""
        should_log, redacted = self.manager.should_track(
            "Chrome", "PRIVATE browsing mode"
        )
        assert should_log is True
        assert redacted == "[REDACTED]"

    def test_exclude_app(self):
        """Adding an app to exclusion should persist."""
        result = self.manager.exclude_app("Discord")
        assert result["success"] is True
        assert "Discord" in self.manager.settings["excluded_apps"]

    def test_exclude_app_duplicate(self):
        """Adding already excluded app should fail."""
        result = self.manager.exclude_app("1Password")
        assert result["success"] is False

    def test_include_app(self):
        """Removing an app from exclusion should work."""
        result = self.manager.include_app("1Password")
        assert result["success"] is True
        assert "1Password" not in self.manager.settings["excluded_apps"]

    def test_include_app_not_found(self):
        """Removing non-excluded app should fail."""
        result = self.manager.include_app("NotExcluded")
        assert result["success"] is False

    def test_add_keyword(self):
        """Adding a redaction keyword should work."""
        result = self.manager.add_keyword("secret")
        assert result["success"] is True
        assert "secret" in self.manager.settings["excluded_title_keywords"]

    def test_add_keyword_duplicate(self):
        """Adding existing keyword should fail."""
        result = self.manager.add_keyword("password")
        assert result["success"] is False

    def test_remove_keyword(self):
        """Removing a keyword should work."""
        result = self.manager.remove_keyword("password")
        assert result["success"] is True

    def test_get_settings(self):
        """get_settings should return current config."""
        settings = self.manager.get_settings()
        assert "excluded_apps" in settings
        assert "excluded_title_keywords" in settings

    def test_settings_persistence(self):
        """Settings should persist to file."""
        self.manager.exclude_app("Slack")
        self.manager._save_settings()

        # Reload
        with open(self.privacy_path, "r") as f:
            saved = json.load(f)

        assert "Slack" in saved["excluded_apps"]
