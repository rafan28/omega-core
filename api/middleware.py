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

    async def dispatch(self, request: Request, call_next):
        # Skip auth for exempt paths
        if request.url.path in self.EXEMPT_PATHS:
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