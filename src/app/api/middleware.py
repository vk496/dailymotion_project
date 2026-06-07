"""HTTP middleware: request-id propagation + structured access logging."""

import socket
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import get_logger, request_id_var

logger = get_logger("api.access")

# Container hostname, surfaced as `X-Served-By` so replica load balancing is visible.
INSTANCE = socket.gethostname()


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Bind a request id to the logging context and emit one access log line."""

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Served-By"] = INSTANCE
            logger.bind(
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=elapsed_ms,
            ).info("request")
            return response
        finally:
            request_id_var.reset(token)
