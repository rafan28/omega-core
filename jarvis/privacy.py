"""
Privacy Manager for Jarvis Core.

Controls what gets tracked and logged by the activity tracker.
Maintains an exclusion list (apps to skip entirely) and a keyword
list (terms that trigger title redaction). Settings are stored in
a separate privacy.json file.
"""

import copy
import json
import os
from jarvis.logger import setup_logger
from jarvis.paths import get_data_dir

logger = setup_logger("jarvis.privacy")

# Privacy config lives in persistent data directory
PRIVACY_PATH = os.path.join(get_data_dir(), "privacy.json")

# Default privacy settings
DEFAULT_SETTINGS = {
    "excluded_apps": ["1Password", "KeePass", "Bitwarden"],
    "excluded_title_keywords": ["password", "private", "incognito"],
}


class PrivacyManager:
    """
    Manages privacy controls for activity tracking.

    Determines whether an application or window title should be tracked,
    and whether titles should be redacted based on keyword matching.
    Settings persist in privacy.json.
    """

    def __init__(self, filepath=None):
        self.privacy_path = filepath or PRIVACY_PATH
        self.settings = self._load_settings()

    def _load_settings(self):
        """Load privacy settings from disk, or create defaults."""
        if os.path.exists(self.privacy_path):
            try:
                with open(self.privacy_path, "r") as f:
                    settings = json.load(f)
                logger.info(f"Loaded privacy settings from {self.privacy_path}")
                return settings
            except (json.JSONDecodeError, IOError) as e:
                logger.warning(f"Failed to load privacy.json: {e}, using defaults")

        # Create default settings file
        defaults = copy.deepcopy(DEFAULT_SETTINGS)
        self._save_settings(defaults)
        return defaults

    def _save_settings(self, settings=None):
        """Save current privacy settings to disk."""
        if settings is None:
            settings = self.settings
        try:
            with open(self.privacy_path, "w") as f:
                json.dump(settings, f, indent=2)
            logger.info("Privacy settings saved.")
        except IOError as e:
            logger.error(f"Failed to save privacy settings: {e}")

    def should_track(self, app_name, window_title):
        """
        Determine whether an activity should be tracked.

        Args:
            app_name: Name of the application (e.g. 'Chrome', 'KeePass').
            window_title: The window title text.

        Returns:
            Tuple of (should_log: bool, redacted_title: str or None).
            - If should_log is False, skip this entry entirely.
            - If redacted_title is not None, use it instead of the
              original window_title.
        """
        # Check if app is excluded entirely
        excluded_apps = self.settings.get("excluded_apps", [])
        for excluded in excluded_apps:
            if excluded.lower() in (app_name or "").lower():
                logger.debug(f"Privacy: skipping excluded app '{app_name}'")
                return False, None

        # Check if window title contains excluded keywords
        keywords = self.settings.get("excluded_title_keywords", [])
        if window_title:
            title_lower = window_title.lower()
            for keyword in keywords:
                if keyword.lower() in title_lower:
                    logger.debug(
                        f"Privacy: redacting title containing '{keyword}'"
                    )
                    return True, "[REDACTED]"

        # No privacy concerns — track normally
        return True, None

    def exclude_app(self, app_name):
        """
        Add an application to the exclusion list.

        Args:
            app_name: Name of the app to exclude.

        Returns:
            dict with success status.
        """
        excluded = self.settings.get("excluded_apps", [])
        if app_name not in excluded:
            excluded.append(app_name)
            self.settings["excluded_apps"] = excluded
            self._save_settings()
            logger.info(f"Excluded app: {app_name}")
            return {"success": True, "message": f"'{app_name}' added to exclusion list."}
        return {"success": False, "message": f"'{app_name}' is already excluded."}

    def include_app(self, app_name):
        """
        Remove an application from the exclusion list.

        Args:
            app_name: Name of the app to include again.

        Returns:
            dict with success status.
        """
        excluded = self.settings.get("excluded_apps", [])
        if app_name in excluded:
            excluded.remove(app_name)
            self.settings["excluded_apps"] = excluded
            self._save_settings()
            logger.info(f"Included app: {app_name}")
            return {"success": True, "message": f"'{app_name}' removed from exclusion list."}
        return {"success": False, "message": f"'{app_name}' is not in the exclusion list."}

    def add_keyword(self, keyword):
        """
        Add a keyword to the title redaction list.

        Args:
            keyword: Keyword to trigger title redaction.

        Returns:
            dict with success status.
        """
        keywords = self.settings.get("excluded_title_keywords", [])
        if keyword.lower() not in [k.lower() for k in keywords]:
            keywords.append(keyword)
            self.settings["excluded_title_keywords"] = keywords
            self._save_settings()
            return {"success": True, "message": f"Keyword '{keyword}' added."}
        return {"success": False, "message": f"Keyword '{keyword}' already exists."}

    def remove_keyword(self, keyword):
        """
        Remove a keyword from the title redaction list.

        Args:
            keyword: Keyword to remove.

        Returns:
            dict with success status.
        """
        keywords = self.settings.get("excluded_title_keywords", [])
        lower_keywords = [k.lower() for k in keywords]
        if keyword.lower() in lower_keywords:
            idx = lower_keywords.index(keyword.lower())
            keywords.pop(idx)
            self.settings["excluded_title_keywords"] = keywords
            self._save_settings()
            return {"success": True, "message": f"Keyword '{keyword}' removed."}
        return {"success": False, "message": f"Keyword '{keyword}' not found."}

    def get_settings(self):
        """Return the current privacy settings."""
        return {
            "excluded_apps": self.settings.get("excluded_apps", []),
            "excluded_title_keywords": self.settings.get("excluded_title_keywords", []),
        }
