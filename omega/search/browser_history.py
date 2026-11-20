"""
Browser History Provider for Omega Core.

Reads and indexes recently visited websites from local browser profiles
(Google Chrome, Microsoft Edge, Brave Browser) on Windows.

Features:
  - Non-blocking SQLite queries using temporary read-only database snapshots
  - In-memory cache with configurable TTL (default: 5 minutes)
  - Fast prefix and substring matching across page titles, domains, and URLs
  - Ranked by frequency (visit_count) and recency (last_visit_time)
  - Zero disk locking or permission interference with running browsers
"""

import json
import os
import shutil
import tempfile
import sqlite3
import time
from urllib.parse import urlparse
from typing import List, Dict, Any, Optional
from jarvis.logger import setup_logger

logger = setup_logger("omega.search.browser_history")


class BrowserHistoryEntry:
    def __init__(
        self,
        title: str,
        url: str,
        domain: str,
        visit_count: int,
        last_visit_time: int,
        is_bookmark: bool = False,
    ):
        self.title = title
        self.url = url
        self.domain = domain
        self.visit_count = visit_count
        self.last_visit_time = last_visit_time
        self.is_bookmark = is_bookmark

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "url": self.url,
            "domain": self.domain,
            "type": "bookmark" if self.is_bookmark else "history",
            "visit_count": self.visit_count,
            "is_bookmark": self.is_bookmark,
        }


class BrowserHistoryProvider:
    """Discovers and caches browsing history & bookmarks from installed Chromium browsers."""

    def __init__(self, cache_ttl_sec: float = 300.0):
        self.cache_ttl_sec = cache_ttl_sec
        self._cached_entries: List[BrowserHistoryEntry] = []
        self._last_scan_time: float = 0.0

        # Candidate history database paths on Windows
        self._db_sources = [
            (
                "chrome",
                os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\User Data\Default\History"),
            ),
            (
                "edge",
                os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\User Data\Default\History"),
            ),
            (
                "brave",
                os.path.expandvars(
                    r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\User Data\Default\History"
                ),
            ),
        ]

        # Candidate bookmark paths on Windows
        self._bookmark_sources = [
            (
                "chrome",
                os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\User Data\Default\Bookmarks"),
            ),
            (
                "edge",
                os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\User Data\Default\Bookmarks"),
            ),
            (
                "brave",
                os.path.expandvars(
                    r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\User Data\Default\Bookmarks"
                ),
            ),
        ]

    def _should_refresh(self) -> bool:
        if not self._cached_entries:
            return True
        return (time.time() - self._last_scan_time) > self.cache_ttl_sec

    def refresh_if_needed(self):
        if not self._should_refresh():
            return
        self.scan_all()

    def scan_all(self):
        """Scan all detected browser profiles (history + bookmarks) and build an in-memory index."""
        all_entries: Dict[str, BrowserHistoryEntry] = {}

        # 1. Scan History Databases
        for browser_name, db_path in self._db_sources:
            if not os.path.isfile(db_path):
                continue

            try:
                entries = self._read_chromium_history(db_path)
                for entry in entries:
                    clean_url = entry.url.rstrip("/")
                    existing = all_entries.get(clean_url)
                    if not existing or entry.visit_count > existing.visit_count:
                        all_entries[clean_url] = entry
            except Exception as e:
                logger.debug(f"History scan failed for {browser_name}: {e}")

        # 2. Scan Bookmarks
        for browser_name, bm_path in self._bookmark_sources:
            if not os.path.isfile(bm_path):
                continue

            try:
                bm_entries = self._read_chromium_bookmarks(bm_path)
                for entry in bm_entries:
                    clean_url = entry.url.rstrip("/")
                    existing = all_entries.get(clean_url)
                    if not existing:
                        all_entries[clean_url] = entry
                    else:
                        existing.is_bookmark = True
                        existing.visit_count = max(existing.visit_count, 40)
            except Exception as e:
                logger.debug(f"Bookmark scan failed for {browser_name}: {e}")

        # Sort primarily by visit count, then recency
        sorted_list = sorted(
            all_entries.values(),
            key=lambda x: (x.is_bookmark, x.visit_count, x.last_visit_time),
            reverse=True,
        )
        self._cached_entries = sorted_list
        self._last_scan_time = time.time()
        logger.info(f"Loaded {len(self._cached_entries)} browser history & bookmark entries")

    def _read_chromium_bookmarks(self, bm_path: str) -> List[BrowserHistoryEntry]:
        """Safely parse Chromium JSON bookmarks file."""
        results: List[BrowserHistoryEntry] = []
        try:
            with open(bm_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            roots = data.get("roots", {})

            def extract(node):
                if isinstance(node, dict):
                    if node.get("type") == "url":
                        u = node.get("url", "")
                        name = node.get("name", "")
                        if u and (u.startswith("http://") or u.startswith("https://")):
                            try:
                                parsed = urlparse(u)
                                domain = parsed.netloc.lower()
                                if domain.startswith("www."):
                                    domain = domain[4:]
                            except Exception:
                                domain = ""
                            results.append(
                                BrowserHistoryEntry(
                                    title=name or domain or u,
                                    url=u,
                                    domain=domain,
                                    visit_count=40,
                                    last_visit_time=int(time.time()),
                                    is_bookmark=True,
                                )
                            )
                    for child in node.get("children", []):
                        extract(child)
                elif isinstance(node, list):
                    for item in node:
                        extract(item)

            for root_key in ("bookmark_bar", "other", "synced"):
                if root_key in roots:
                    extract(roots[root_key])
        except Exception as e:
            logger.debug(f"Could not read bookmarks at {bm_path}: {e}")
        return results
        self._last_scan_time = time.time()
        logger.info(f"Loaded {len(self._cached_entries)} browser history entries")

    def _read_chromium_history(self, db_path: str) -> List[BrowserHistoryEntry]:
        """Safely copy the browser SQLite file to temp and query URL visits."""
        temp_dir = tempfile.gettempdir()
        temp_db = os.path.join(temp_dir, f"omega_hist_{os.getpid()}_{int(time.time() * 1000)}.db")

        results: List[BrowserHistoryEntry] = []
        try:
            # Copy avoids lock contention with running browser processes
            shutil.copy2(db_path, temp_db)
            conn = sqlite3.connect(temp_db, timeout=2.0)
            cursor = conn.cursor()

            query = """
                SELECT url, title, visit_count, last_visit_time
                FROM urls
                WHERE url LIKE 'http://%' OR url LIKE 'https://%'
                ORDER BY visit_count DESC, last_visit_time DESC
                LIMIT 500
            """
            cursor.execute(query)
            rows = cursor.fetchall()

            for url, title, visit_count, last_visit in rows:
                if not url or url.startswith("chrome://") or url.startswith("edge://"):
                    continue

                try:
                    parsed = urlparse(url)
                    domain = parsed.netloc.lower()
                    if domain.startswith("www."):
                        domain = domain[4:]
                except Exception:
                    domain = ""

                clean_title = (title or domain or url).strip()
                results.append(
                    BrowserHistoryEntry(
                        title=clean_title,
                        url=url,
                        domain=domain,
                        visit_count=visit_count or 1,
                        last_visit_time=last_visit or 0,
                    )
                )

            conn.close()
        except Exception as e:
            logger.debug(f"Could not read database at {db_path}: {e}")
        finally:
            if os.path.exists(temp_db):
                try:
                    os.remove(temp_db)
                except Exception:
                    pass

        return results

    def query(self, text: str, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Query matching websites from history and bookmarks.
        Returns empty if text is empty.
        Prioritizes:
          1. Exact domain match (e.g. youtube.com)
          2. Domain prefix / name match (e.g. github -> github.com)
          3. Domain prefix (e.g. y or you -> youtube.com)
          4. Root domain bonus (homepage over subpages)
          5. Bookmarks and visit frequency
        """
        self.refresh_if_needed()
        clean = text.strip().lower()
        if not clean:
            return []

        q_len = len(clean)
        scored = []
        for entry in self._cached_entries:
            d = entry.domain
            t = entry.title.lower()
            score = 0
            is_strong = False

            # 1. Exact domain match
            if d == clean:
                score = 260
                is_strong = True
            # 2. Domain prefix name match (e.g. 'github' matches 'github.com')
            elif d.split('.')[0] == clean:
                score = 250
                is_strong = True
            # 3. Domain prefix match (e.g. 'y' or 'you' starts 'youtube.com')
            elif d.startswith(clean):
                if q_len == 1:
                    # Single char: require at least 2 visits or bookmark to be strong
                    if entry.visit_count >= 2 or entry.is_bookmark:
                        score = 220
                        is_strong = True
                    else:
                        score = 50
                else:
                    score = 210
                    is_strong = True
            elif f".{clean}" in d:
                score = 150
            elif t == clean:
                score = 160
                is_strong = True
            elif t.startswith(clean):
                score = 120
                if q_len >= 2 or entry.is_bookmark:
                    is_strong = True
            elif f" {clean}" in t:
                score = 80
            elif clean in d:
                score = 60
            elif clean in t:
                score = 40

            if score > 0:
                # Root domain bonus: prefer https://domain.com/ over deep URLs when query matches domain
                clean_url = entry.url.rstrip("/")
                if clean_url in (f"https://{d}", f"http://{d}", f"https://www.{d}", f"http://www.{d}"):
                    score += 35

                # Bookmark bonus
                if entry.is_bookmark:
                    score += 25

                # Frequency boost (capped at +30)
                score += min(entry.visit_count, 30)

                d_dict = entry.to_dict()
                d_dict["is_strong_match"] = is_strong
                scored.append((score, d_dict))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:limit]]


_global_history_provider: Optional[BrowserHistoryProvider] = None


def get_browser_history_provider() -> BrowserHistoryProvider:
    global _global_history_provider
    if _global_history_provider is None:
        _global_history_provider = BrowserHistoryProvider()
        # Initial scan in background
        import threading
        t = threading.Thread(
            target=_global_history_provider.scan_all,
            daemon=True,
            name="omega-browser-history",
        )
        t.start()
    return _global_history_provider
