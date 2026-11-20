from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from jarvis.config import get

class APIKeyMiddleware(BaseHTTPMiddleware):
    """
    Simple API key authentication middleware.
    Checks for X-API-Key header on all requests except /docs and /health.
    """

    EXEMPT_PATHS = {"/", "/docs", "/health", "/openapi.json", "/redoc"}
    EXEMPT_PREFIXES = ("/app", "/static", "/frontend")
    EXEMPT_EXTENSIONS = (".html", ".css", ".js", ".png", ".svg", ".ico", ".woff2", ".ttf")

    async def dispatch(self, request: Request, call_next):
        # Never auth CORS preflights — browsers cannot attach custom headers
        # to OPTIONS probes (breaks the Tauri shell and any cross-origin UI).
        if request.method == "OPTIONS":
            return await call_next(request)

        # Skip auth for exempt paths and frontend static files
        path = request.url.path
        if (
            path in self.EXEMPT_PATHS
            or any(path.startswith(p) for p in self.EXEMPT_PREFIXES)
            or any(path.endswith(ext) for ext in self.EXEMPT_EXTENSIONS)
        ):
            return await call_next(request)

        api_key = get("api_key", None)

        # If no API key configured, allow all requests
        if not api_key:
            return await call_next(request)

        # Check the header
        provided_key = request.headers.get("X-API-Key")
        if provided_key != api_key:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key"}
            )

        return await call_next(request)