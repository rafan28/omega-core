"""
Search Suggestion Provider for Omega Core.

Provides a unified autocomplete engine for Web Search mode:
  1. Local browser history (Chrome, Edge, Brave): visited websites (title, domain, direct URL)
  2. Google search query suggestions
  3. Recent searches made through Omega
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
import httpx
from jarvis.logger import setup_logger
from omega.search.browser_history import get_browser_history_provider

logger = setup_logger("omega.search.suggestions")


class SuggestionProvider(ABC):
    """Abstract base class for search autocomplete providers."""

    @abstractmethod
    def get_suggestions(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Retrieve structured search suggestions for the given query."""
        pass


import threading
import time

class GoogleSuggestionProvider:
    """Retrieves real-time query suggestions from Google's complete service."""

    GOOGLE_SUGGEST_URL = "https://suggestqueries.google.com/complete/search"

    def __init__(self, timeout_sec: float = 2.0):
        self.timeout_sec = timeout_sec
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/125.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json",
        }
        self._lock = threading.Lock()
        self._cache: Dict[str, tuple[float, List[str]]] = {}
        self._client: Optional[httpx.Client] = None
        self._init_client()

    def _init_client(self):
        try:
            self._client = httpx.Client(
                timeout=self.timeout_sec,
                follow_redirects=True,
                limits=httpx.Limits(max_keepalive_connections=5, max_connections=10, keepalive_expiry=60.0),
                headers=self.headers,
            )
        except Exception as e:
            logger.debug(f"Failed to initialize pooled httpx client: {e}")
            self._client = None

    def get_suggestions(self, query: str, limit: int = 5) -> List[str]:
        clean_q = query.strip()
        if len(clean_q) < 2:
            return []

        lower_q = clean_q.lower()
        now = time.time()

        # Check memory cache first (< 0.01ms)
        with self._lock:
            cached = self._cache.get(lower_q)
            if cached:
                cached_time, cached_items = cached
                if now - cached_time < 120.0:  # 2 minute TTL
                    return cached_items[:limit]

        try:
            with self._lock:
                if self._client is None or self._client.is_closed:
                    self._init_client()
                client = self._client

            if client is None:
                return []

            resp = client.get(
                self.GOOGLE_SUGGEST_URL,
                params={"client": "chrome", "q": clean_q},
            )

            if resp.status_code != 200:
                return []

            data = resp.json()
            if isinstance(data, list) and len(data) >= 2 and isinstance(data[1], list):
                raw_suggestions = data[1]
                clean_results = []
                seen = set()

                for item in raw_suggestions:
                    if isinstance(item, str):
                        s = item.strip()
                        if s and s.lower() not in seen:
                            clean_results.append(s)
                            seen.add(s.lower())
                            if len(clean_results) >= limit:
                                break

                with self._lock:
                    # Bound cache to 150 items
                    if len(self._cache) > 150:
                        self._cache.clear()
                    self._cache[lower_q] = (now, clean_results)

                return clean_results
            return []
        except Exception as e:
            logger.debug(f"Google autocomplete skipped for '{clean_q}': {e}")
            # If client encountered an issue, reset it for next call
            with self._lock:
                if self._client:
                    try:
                        self._client.close()
                    except Exception:
                        pass
                self._client = None
            return []


from urllib.parse import urlparse


class UnifiedWebSuggestionProvider(SuggestionProvider):
    """
    Combines previously visited browser websites, bookmarks, previous searches,
    installed apps, and Google search autocomplete.
    Prioritizes visited websites and exact domain prefix matches for address-bar-like experience.
    """

    def __init__(self):
        self.google_provider = GoogleSuggestionProvider()
        self.browser_history = get_browser_history_provider()

    def get_suggestions(self, query: str, limit: int = 6) -> List[Dict[str, Any]]:
        clean_q = query.strip().lower()
        if not clean_q:
            return []

        results: List[Dict[str, Any]] = []
        seen_keys = set()

        # 1. Direct URL or Domain check
        if clean_q.startswith("http://") or clean_q.startswith("https://"):
            try:
                parsed = urlparse(query.strip())
                domain = parsed.netloc.lower().removeprefix("www.")
            except Exception:
                domain = clean_q
            results.append({
                "type": "url",
                "title": query.strip(),
                "url": query.strip(),
                "domain": domain,
                "query": query.strip(),
                "is_strong_match": True,
            })
            seen_keys.add(query.strip().lower())
        elif "." in clean_q and " " not in clean_q and any(
            clean_q.endswith(t) or f"{t}/" in clean_q
            for t in (
                ".com", ".org", ".net", ".edu", ".gov", ".io",
                ".dev", ".ai", ".in", ".co", ".app", ".tv", ".me"
            )
        ):
            domain = clean_q.split("/")[0].removeprefix("www.")
            url = f"https://{query.strip()}"
            results.append({
                "type": "url",
                "title": query.strip(),
                "url": url,
                "domain": domain,
                "query": query.strip(),
                "is_strong_match": True,
            })
            seen_keys.add(url.lower())
            seen_keys.add(domain)

        # 2. Browser history & bookmarks matches
        try:
            history_matches = self.browser_history.query(clean_q, limit=4)
            for h in history_matches:
                key = h.get("url") or h.get("domain") or h.get("title")
                if key and key.lower() not in seen_keys:
                    seen_keys.add(key.lower())
                    if h.get("domain"):
                        seen_keys.add(h["domain"].lower())
                    results.append({
                        "type": h.get("type", "history"),
                        "title": h.get("title", ""),
                        "url": h.get("url", ""),
                        "domain": h.get("domain", ""),
                        "query": h.get("title", ""),
                        "visit_count": h.get("visit_count", 0),
                        "is_strong_match": h.get("is_strong_match", False),
                    })
        except Exception as e:
            logger.debug(f"History query error: {e}")

        # 3. Matching Desktop Apps
        try:
            from omega.service import get_omega_service
            svc = get_omega_service()
            if svc and svc.search and svc.search.items:
                for it in svc.search.items:
                    if it.get("type") == "app" and it.get("id") != "dyn_ai":
                        title = it.get("title", "")
                        t_lower = title.lower()
                        if t_lower == clean_q or t_lower.startswith(clean_q) or clean_q in t_lower:
                            app_key = f"app_{it.get('id')}"
                            if app_key not in seen_keys and t_lower not in seen_keys:
                                seen_keys.add(app_key)
                                seen_keys.add(t_lower)
                                results.append({
                                    "type": "app",
                                    "title": title,
                                    "sub": it.get("sub", "Application"),
                                    "path": it.get("path", ""),
                                    "target": it.get("target", ""),
                                    "command": it.get("command", ""),
                                    "id": it.get("id", ""),
                                    "icon": it.get("icon", ""),
                                    "query": title,
                                    "is_strong_match": t_lower.startswith(clean_q),
                                })
                                if len(results) >= limit - 1:
                                    break
        except Exception as e:
            logger.debug(f"Desktop apps matching error: {e}")

        # 4. Recent search queries from Omega History
        try:
            from omega.service import get_omega_service
            svc = get_omega_service()
            if svc and svc.history:
                recent_queries = svc.history.get_recent_queries(limit=6)
                for rq in recent_queries:
                    rq_lower = rq.lower()
                    if clean_q in rq_lower and rq_lower not in seen_keys:
                        seen_keys.add(rq_lower)
                        results.append({
                            "type": "history",
                            "title": rq,
                            "query": rq,
                            "sub": "Recent Search",
                            "is_strong_match": False,
                        })
                        if len(results) >= limit:
                            break
        except Exception as e:
            logger.debug(f"Recent queries query error: {e}")

        # 5. Google Search query suggestions
        remaining = limit - len(results)
        if remaining > 0 and len(clean_q) >= 2:
            try:
                google_sugs = self.google_provider.get_suggestions(clean_q, limit=remaining)
                for s in google_sugs:
                    s_lower = s.lower()
                    if s_lower not in seen_keys:
                        seen_keys.add(s_lower)
                        results.append({
                            "type": "search",
                            "title": s,
                            "query": s,
                            "is_strong_match": False,
                        })
            except Exception as e:
                logger.debug(f"Google suggestions error: {e}")

        return results[:limit]


_DEFAULT_PROVIDER: Optional[SuggestionProvider] = None


def get_default_suggestion_provider() -> SuggestionProvider:
    """Return the singleton instance of the default SuggestionProvider."""
    global _DEFAULT_PROVIDER
    if _DEFAULT_PROVIDER is None:
        _DEFAULT_PROVIDER = UnifiedWebSuggestionProvider()
    return _DEFAULT_PROVIDER
