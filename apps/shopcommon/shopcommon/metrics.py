"""Prometheus metrics for every service.

RED method per service, labelled by *route template* (/products/{product_id}),
never by raw path (/products/p-100): raw paths explode label cardinality and
can take Prometheus down.

    http_requests_total{service, method, route, status}       counter  -> Rate, Errors
    http_request_duration_seconds{service, method, route}     histogram -> Duration
    http_requests_in_progress{service}                        gauge     -> saturation hint
    dependency_requests_total{service, dependency, outcome}   counter   -> outbound health
    dependency_request_duration_seconds{service, dependency}  histogram
    app_info{service, version}                                gauge = 1 -> version on dashboards
"""
from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.routing import Match

# Buckets chosen around our latency SLO thresholds (100 ms, 300 ms, 1 s).
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 2.5, 5.0, 10.0)

EXCLUDED = {"/metrics", "/healthz", "/readyz"}


class Metrics:
    """Holds the metric objects. One instance per process (per registry)."""

    def __init__(self, registry: CollectorRegistry = REGISTRY):
        self.registry = registry
        self.requests = Counter(
            "http_requests_total", "HTTP requests handled", ["service", "method", "route", "status"], registry=registry
        )
        self.latency = Histogram(
            "http_request_duration_seconds", "HTTP request latency", ["service", "method", "route"],
            buckets=LATENCY_BUCKETS, registry=registry,
        )
        self.in_progress = Gauge("http_requests_in_progress", "HTTP requests in flight", ["service"], registry=registry)
        self.dep_requests = Counter(
            "dependency_requests_total", "Outbound calls to dependencies", ["service", "dependency", "outcome"], registry=registry
        )
        self.dep_latency = Histogram(
            "dependency_request_duration_seconds", "Outbound call latency", ["service", "dependency"],
            buckets=LATENCY_BUCKETS, registry=registry,
        )
        self.info = Gauge("app_info", "Static app info (value is always 1)", ["service", "version"], registry=registry)


_default: Metrics | None = None


def get_metrics() -> Metrics:
    global _default
    if _default is None:
        _default = Metrics()
    return _default


def route_template(request: Request) -> str:
    for route in request.app.routes:
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            return getattr(route, "path", request.url.path)
    return "unmatched"  # 404s on random paths all share one label value


class MetricsMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, service: str, metrics: Metrics):
        super().__init__(app)
        self.service = service
        self.m = metrics

    async def dispatch(self, request: Request, call_next):
        if request.url.path in EXCLUDED:
            return await call_next(request)
        route = route_template(request)
        self.m.in_progress.labels(self.service).inc()
        start = time.perf_counter()
        status = "500"
        try:
            response = await call_next(request)
            status = str(response.status_code)
            return response
        finally:
            elapsed = time.perf_counter() - start
            self.m.in_progress.labels(self.service).dec()
            self.m.requests.labels(self.service, request.method, route, status).inc()
            # Exemplar: attach the trace id to this latency sample. Grafana shows it as a dot
            # on the latency graph that opens the exact slow trace in Tempo.
            exemplar = None
            try:
                from .tracing import current_ids

                trace_id, _ = current_ids()
                exemplar = {"trace_id": trace_id} if trace_id else None
            except ImportError:
                pass
            self.m.latency.labels(self.service, request.method, route).observe(elapsed, exemplar=exemplar)


def instrument(app: FastAPI, service: str, version: str, metrics: Metrics | None = None) -> Metrics:
    """Add the middleware and a /metrics endpoint to an app."""
    metrics = metrics or get_metrics()
    metrics.info.labels(service, version).set(1)
    app.add_middleware(MetricsMiddleware, service=service, metrics=metrics)

    @app.get("/metrics", include_in_schema=False)
    def metrics_endpoint(request: Request) -> Response:
        # Exemplars are only part of the OpenMetrics format; Prometheus asks for it in Accept.
        if "application/openmetrics-text" in request.headers.get("accept", ""):
            from prometheus_client.openmetrics.exposition import CONTENT_TYPE_LATEST as OM_TYPE
            from prometheus_client.openmetrics.exposition import generate_latest as om_latest

            return Response(om_latest(metrics.registry), media_type=OM_TYPE)
        return Response(generate_latest(metrics.registry), media_type=CONTENT_TYPE_LATEST)

    return metrics


@contextmanager
def track_dependency(metrics: Metrics, service: str, dependency: str) -> Iterator[dict]:
    """Time an outbound call and count its outcome.

        with track_dependency(m, "orders", "catalog") as call:
            resp = client.get(...)
            call["outcome"] = "success"     # default on no exception
    """
    state = {"outcome": "success"}
    start = time.perf_counter()
    try:
        yield state
    except Exception as exc:
        if state["outcome"] == "success":  # keep a more specific outcome set by the caller
            state["outcome"] = type(exc).__name__
        raise
    finally:
        metrics.dep_latency.labels(service, dependency).observe(time.perf_counter() - start)
        metrics.dep_requests.labels(service, dependency, state["outcome"]).inc()
