import time
import uuid
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from jarvis.logger import api_logger


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """
    Logs every request and response with timing information and unique request IDs.
    """

    SKIP_PATHS = {"/health", "/favicon.ico"}

    async def dispatch(self, request: Request, call_next):
        if request.url.path in self.SKIP_PATHS:
            return await call_next(request)

        request_id = str(uuid.uuid4())[:8]
        start_time = time.time()

        api_logger.info(
            f"[{request_id}] >> {request.method} {request.url.path} "
            f"| client: {request.client.host if request.client else 'unknown'}"
        )

        try:
            response = await call_next(request)
        except Exception as e:
            api_logger.error(f"[{request_id}] ✗ ERROR: {str(e)}")
            raise

        duration_ms = round((time.time() - start_time) * 1000)
        status = response.status_code

        log_fn = api_logger.info if status < 400 else api_logger.warning
        log_fn(f"[{request_id}] << {status} | {duration_ms}ms")

        response.headers["X-Request-ID"] = request_id
        return response