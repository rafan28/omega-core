import time
from collections import defaultdict
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from jarvis.config import get

class RateLimiterMiddleware(BaseHTTPMiddleware):
    """
    Simple in-memory rate limiter.
    Limits requests per IP address within a time window.
    """

    def __init__(self, app, requests_per_minute=60):
        super().__init__(app)
        self.requests_per_minute = requests_per_minute
        self.window_seconds = 60
        # {ip: [timestamp1, timestamp2, ...]}
        self._request_counts = defaultdict(list)

    def _is_rate_limited(self, client_ip):
        """Check if client has exceeded rate limit."""
        now = time.time()
        window_start = now - self.window_seconds

        # Remove timestamps outside the window
        self._request_counts[client_ip] = [
            ts for ts in self._request_counts[client_ip]
            if ts > window_start
        ]

        # Check if over limit
        if len(self._request_counts[client_ip]) >= self.requests_per_minute:
            return True

        # Record this request
        self._request_counts[client_ip].append(now)
        return False

    async def dispatch(self, request: Request, call_next):
        # Never count or block CORS preflights — they are browser overhead,
        # not API traffic (the palette fires one per keystroke).
        if request.method == "OPTIONS":
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"

        if self._is_rate_limited(client_ip):
            resp = JSONResponse(
                status_code=429,
                content={
                    "detail": f"Rate limit exceeded. Max {self.requests_per_minute} requests per minute."
                }
            )
            # Attach CORS headers so the browser can read the 429 properly
            origin = request.headers.get("origin")
            if origin:
                resp.headers["Access-Control-Allow-Origin"] = origin
                resp.headers["Vary"] = "Origin"
            return resp

        return await call_next(request)