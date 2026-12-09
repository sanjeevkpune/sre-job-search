"""frontend: serves the web page and is the single entry point (API gateway)
for /api/*. It forwards to catalog and orders."""
from __future__ import annotations

import os
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from prometheus_client import Counter
from shopcommon.config import env, env_float
from shopcommon.faults import install_faults
from shopcommon.health import health_router
from shopcommon.logging import setup_logging
from shopcommon.metrics import instrument, track_dependency
from shopcommon.middleware import RequestLogMiddleware
from shopcommon.tracing import instrument_fastapi, instrument_httpx, setup_tracing
from starlette.concurrency import run_in_threadpool

SERVICE = "frontend"
VERSION = os.getenv("APP_VERSION", "dev")
STATIC = Path(__file__).parent / "static"
log = setup_logging(SERVICE, os.getenv("LOG_LEVEL", "INFO"))
setup_tracing(SERVICE, VERSION)


_DEGRADED = None


def _degraded_counter(metrics):
    global _DEGRADED
    if _DEGRADED is None:
        _DEGRADED = Counter("frontend_degraded_responses_total", "Responses served from fallback", ["route"],
                            registry=metrics.registry)
    return _DEGRADED


def create_app(catalog_url: str | None = None, orders_url: str | None = None, transport: httpx.BaseTransport | None = None) -> FastAPI:
    timeout = env_float("UPSTREAM_TIMEOUT_S", 3.0)
    upstreams = {
        "catalog": httpx.Client(base_url=catalog_url or env("CATALOG_URL", "http://localhost:8001"), timeout=timeout, transport=transport),
        "orders": httpx.Client(base_url=orders_url or env("ORDERS_URL", "http://localhost:8002"), timeout=timeout, transport=transport),
    }

    for client in upstreams.values():
        instrument_httpx(client)

    app = FastAPI(title="frontend", version=VERSION)
    app.add_middleware(RequestLogMiddleware)
    metrics = instrument(app, SERVICE, VERSION)
    DEGRADED = _degraded_counter(metrics)
    install_faults(app)
    instrument_fastapi(app)
    app.include_router(health_router())

    # Graceful degradation (week 6): remember the last good product list and serve it,
    # marked stale, when catalog is down. Browsing keeps working; only checkout fails.
    last_good: dict[str, object] = {}

    def forward(name: str, method: str, path: str, request: Request, body: bytes | None = None):
        headers = {"x-request-id": getattr(request.state, "request_id", "")}
        if body:
            headers["content-type"] = "application/json"
        try:
            with track_dependency(metrics, SERVICE, name) as call:
                resp = upstreams[name].request(method, path, content=body, headers=headers, params=dict(request.query_params))
                if resp.status_code >= 500:
                    call["outcome"] = "http_5xx"
        except httpx.HTTPError as exc:
            log.error("upstream call failed", extra={"upstream": name, "error": exc.__class__.__name__})
            return JSONResponse({"detail": f"{name} unavailable"}, status_code=503)
        return JSONResponse(resp.json(), status_code=resp.status_code)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/version")
    def version() -> dict:
        return {"service": SERVICE, "version": VERSION}

    @app.get("/api/products")
    def products(request: Request):
        resp = forward("catalog", "GET", "/products", request)
        if resp.status_code == 200:
            last_good["products"] = resp.body
        elif resp.status_code >= 500 and "products" in last_good:
            log.warning("serving stale product list", extra={"upstream_status": resp.status_code})
            DEGRADED.labels("products").inc()
            return Response(last_good["products"], media_type="application/json",
                            headers={"x-served-stale": "true", "warning": '110 - "Response is stale"'})
        return resp

    @app.get("/api/products/{product_id}")
    def product(product_id: str, request: Request):
        return forward("catalog", "GET", f"/products/{product_id}", request)

    @app.post("/api/orders")
    async def place_order(request: Request):
        body = await request.body()
        # forward() does blocking I/O. Calling it directly in an async handler froze the whole
        # event loop while orders was slow, so browsing got slow too (chaos run: catalog-slow).
        # Run it in the thread pool, like FastAPI does for plain `def` handlers.
        return await run_in_threadpool(forward, "orders", "POST", "/orders", request, body)

    @app.get("/api/orders")
    def orders(request: Request):
        return forward("orders", "GET", "/orders", request)

    @app.get("/api/orders/{order_id}")
    def order(order_id: str, request: Request):
        return forward("orders", "GET", f"/orders/{order_id}", request)

    return app


app = create_app()
