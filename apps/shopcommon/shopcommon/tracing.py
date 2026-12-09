"""OpenTelemetry tracing.

Every service creates spans for incoming HTTP requests (FastAPI), outgoing HTTP
calls (httpx) and database queries (SQLAlchemy). The W3C `traceparent` header
carries the trace id from frontend -> orders -> catalog, so one trace shows the
whole request.

Export: OTLP over HTTP to OTEL_EXPORTER_OTLP_ENDPOINT (e.g. http://otel-collector:4318).
If the variable is unset, tracing still runs in-process (trace ids appear in logs)
but nothing is exported, so unit tests and plain local runs need no collector.
"""
from __future__ import annotations

import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

_configured = False


def setup_tracing(service: str, version: str) -> trace.Tracer:
    """Configure the global tracer provider once per process."""
    global _configured
    if not _configured:
        resource = Resource.create({
            "service.name": service,
            "service.version": version,
            "deployment.environment": os.getenv("DEPLOY_ENV", "local"),
        })
        # Head sampling: keep this fraction of new traces; children follow their parent's decision.
        ratio = float(os.getenv("OTEL_TRACES_SAMPLER_RATIO", "1.0"))
        provider = TracerProvider(resource=resource, sampler=ParentBased(TraceIdRatioBased(ratio)))
        if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))  # reads the endpoint from env
        trace.set_tracer_provider(provider)
        _configured = True
    return trace.get_tracer(service)


def instrument_fastapi(app) -> None:
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,readyz,metrics")


def instrument_httpx(client) -> None:
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

    HTTPXClientInstrumentor.instrument_client(client)


def instrument_sqlalchemy(engine) -> None:
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    SQLAlchemyInstrumentor().instrument(engine=engine)


def current_ids() -> tuple[str | None, str | None]:
    """(trace_id, span_id) of the active span as hex strings, or (None, None)."""
    ctx = trace.get_current_span().get_span_context()
    if not ctx.is_valid:
        return None, None
    return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")
