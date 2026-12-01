"""OpenTelemetry tracing — export to cluster OTel Collector via OTLP gRPC.

Initialisation is skipped when ``OTEL_COLLECTOR_ENDPOINT`` is empty so that
local development is completely unaffected.
"""

from __future__ import annotations

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.resources import Resource, SERVICE_NAME

from app.config import settings

_initialised = False


def init_tracing(app, db_engine=None) -> None:
    """Instrument the FastAPI application with OpenTelemetry.

    Auto-instruments FastAPI, SQLAlchemy, Redis, httpx and stdlib logging.
    Does nothing if ``settings.OTEL_COLLECTOR_ENDPOINT`` is not configured.
    """
    global _initialised
    if _initialised or not settings.OTEL_COLLECTOR_ENDPOINT:
        return

    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
    from opentelemetry.instrumentation.redis import RedisInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.instrumentation.logging import LoggingInstrumentor

    resource = Resource.create(
        {
            SERVICE_NAME: settings.OTEL_SERVICE_NAME,
            "service.version": settings.APP_VERSION,
            "deployment.environment": settings.ENV,
        }
    )

    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(
        endpoint=settings.OTEL_COLLECTOR_ENDPOINT,
        insecure=True,
    )
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)

    FastAPIInstrumentor.instrument_app(app, excluded_urls="health,ready,metrics")

    if db_engine is not None:
        SQLAlchemyInstrumentor().instrument(engine=db_engine)

    RedisInstrumentor().instrument()
    HTTPXClientInstrumentor().instrument()
    LoggingInstrumentor().instrument(set_logging_format=True)

    _initialised = True


def get_tracer(name: str) -> trace.Tracer:
    """Return a ``Tracer`` for manual span creation in business code."""
    return trace.get_tracer(name)
