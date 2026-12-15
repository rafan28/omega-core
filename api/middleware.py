import hmac
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from jarvis.config import get, is_placeholder_api_key


class APIKeyMiddleware(BaseHTTPMiddleware):
    """
    API key authentication middleware.
    Enforces X-API-Key header on all non-exempt endpoints (fail-closed).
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

        # Fail closed if no valid non-placeholder API key is available
        if is_placeholder_api_key(api_key):
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key"}
            )

        # Constant-time header comparison
        provided_key = request.headers.get("X-API-Key") or ""
        if not hmac.compare_digest(provided_key, api_key):
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key"}
            )

        return await call_next(request)