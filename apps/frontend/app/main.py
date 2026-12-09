"""frontend: serves the web page and is the single entry point (API gateway)
for /api/*. It forwards to catalog and orders."""
from __future__ import annotations

import os
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from shopcommon.config import env, env_float
from shopcommon.faults import install_faults
from shopcommon.health import health_router
from shopcommon.logging import setup_logging
from shopcommon.metrics import instrument, track_dependency
from shopcommon.middleware import RequestLogMiddleware
from shopcommon.tracing import instrument_fastapi, instrument_httpx, setup_tracing

SERVICE = "frontend"
VERSION = os.getenv("APP_VERSION", "dev")
STATIC = Path(__file__).parent / "static"
log = setup_logging(SERVICE, os.getenv("LOG_LEVEL", "INFO"))
setup_tracing(SERVICE, VERSION)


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
    install_faults(app)
    instrument_fastapi(app)
    app.include_router(health_router())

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
        return forward("catalog", "GET", "/products", request)

    @app.get("/api/products/{product_id}")
    def product(product_id: str, request: Request):
        return forward("catalog", "GET", f"/products/{product_id}", request)

    @app.post("/api/orders")
    async def place_order(request: Request):
        return forward("orders", "POST", "/orders", request, await request.body())

    @app.get("/api/orders")
    def orders(request: Request):
        return forward("orders", "GET", "/orders", request)

    @app.get("/api/orders/{order_id}")
    def order(order_id: str, request: Request):
        return forward("orders", "GET", f"/orders/{order_id}", request)

    return app


app = create_app()
