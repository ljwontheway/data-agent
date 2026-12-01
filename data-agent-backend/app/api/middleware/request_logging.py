"""HTTP request/response logging middleware.

Generates a ``request_id`` for every request and attaches it (along with the
OpenTelemetry ``trace_id`` when available) to Loguru's context so that all
log lines emitted during a single request can be correlated.
"""

from __future__ import annotations

import time
import uuid

from loguru import logger
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.config import settings


def _silent_paths() -> set[str]:
    raw = settings.REQUEST_LOG_SILENT_PATHS
    return {item.strip() for item in raw.split(",") if item.strip()}


def _current_trace_id() -> str:
    """Return the active OTel trace-id hex string, or empty if tracing is off."""
    try:
        from opentelemetry import trace

        ctx = trace.get_current_span().get_span_context()
        if ctx and ctx.trace_id:
            return format(ctx.trace_id, "032x")
    except Exception:
        pass
    return ""


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        trace_id = _current_trace_id()
        start = time.perf_counter()
        silent_paths = _silent_paths()
        should_log = request.url.path not in silent_paths

        with logger.contextualize(request_id=request_id, trace_id=trace_id):
            if should_log:
                logger.info(
                    "Request started: {method} {path}",
                    method=request.method,
                    path=request.url.path,
                )

            response = await call_next(request)

            duration_ms = (time.perf_counter() - start) * 1000
            if should_log:
                logger.info(
                    "Request completed: {status} {duration:.1f}ms",
                    status=response.status_code,
                    duration=duration_ms,
                )

            response.headers["X-Request-ID"] = request_id
            return response
