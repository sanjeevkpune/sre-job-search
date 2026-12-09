"""catalog: product list, prices and stock."""
from __future__ import annotations

import copy
import os
from collections import OrderedDict

from fastapi import FastAPI, Header, HTTPException, Response
from prometheus_client import Counter, Gauge
from pydantic import BaseModel, Field
from shopcommon.faults import install_faults
from shopcommon.health import health_router
from shopcommon.logging import setup_logging
from shopcommon.metrics import get_metrics, instrument
from shopcommon.middleware import RequestLogMiddleware
from shopcommon.tracing import instrument_fastapi, setup_tracing

from .data import PRODUCTS

SERVICE = "catalog"
VERSION = os.getenv("APP_VERSION", "dev")
log = setup_logging(SERVICE, os.getenv("LOG_LEVEL", "INFO"))
tracer = setup_tracing(SERVICE, VERSION)

# Business metrics: what the shop is doing, not just how the HTTP layer is doing.
_registry = get_metrics().registry
STOCK = Gauge("catalog_stock_units", "Units in stock per product", ["product_id"], registry=_registry)
RESERVATIONS = Counter("catalog_reservations_total", "Stock reservations by outcome", ["outcome"], registry=_registry)


class Product(BaseModel):
    id: str
    name: str
    price: float
    stock: int


class ReserveRequest(BaseModel):
    quantity: int = Field(gt=0, le=100)


def create_app() -> FastAPI:
    app = FastAPI(title="catalog", version=VERSION)
    app.state.products = {p["id"]: copy.deepcopy(p) for p in PRODUCTS}
    # Load tests and chaos runs sell out the tiny lab stock in seconds; scale it up for them.
    for product in app.state.products.values():
        product["stock"] *= int(os.getenv("CATALOG_STOCK_SCALE", "1"))
    # Idempotency: remember the result of each Idempotency-Key, so a retried
    # reservation (after a timeout) is not applied twice. Bounded LRU; production
    # would keep this in Redis/DynamoDB with a TTL.
    app.state.idempotency = OrderedDict()
    IDEMPOTENCY_MAX = 10_000

    def remember(key: str | None, result: dict) -> None:
        if key:
            app.state.idempotency[key] = result
            if len(app.state.idempotency) > IDEMPOTENCY_MAX:
                app.state.idempotency.popitem(last=False)
    app.add_middleware(RequestLogMiddleware)
    instrument(app, SERVICE, VERSION)
    install_faults(app)
    instrument_fastapi(app)
    app.include_router(health_router({"products_loaded": lambda: bool(app.state.products)}))
    for p in app.state.products.values():
        STOCK.labels(p["id"]).set(p["stock"])

    @app.get("/")
    def root() -> dict:
        return {"service": SERVICE, "version": VERSION}

    @app.get("/products", response_model=list[Product])
    def list_products() -> list[dict]:
        return list(app.state.products.values())

    @app.get("/products/{product_id}", response_model=Product)
    def get_product(product_id: str) -> dict:
        product = app.state.products.get(product_id)
        if not product:
            raise HTTPException(status_code=404, detail="product not found")
        return product

    @app.post("/products/{product_id}/reserve", response_model=Product)
    def reserve(product_id: str, body: ReserveRequest, response: Response,
                idempotency_key: str | None = Header(None)) -> dict:
        # A manual span with business attributes: searchable in Tempo (product.id = "p-101").
        with tracer.start_as_current_span("catalog.reserve") as span:
            span.set_attribute("product.id", product_id)
            span.set_attribute("reserve.quantity", body.quantity)
            if idempotency_key and idempotency_key in app.state.idempotency:
                RESERVATIONS.labels("replayed").inc()
                response.headers["idempotent-replay"] = "true"
                span.set_attribute("idempotent.replay", True)
                return app.state.idempotency[idempotency_key]
            result = _reserve(product_id, body)
            remember(idempotency_key, dict(result))
            return result

    @app.post("/products/{product_id}/release", response_model=Product)
    def release(product_id: str, body: ReserveRequest, response: Response,
                idempotency_key: str | None = Header(None)) -> dict:
        """Compensation: give stock back when an order fails after reserving."""
        key = f"release:{idempotency_key}" if idempotency_key else None
        if key and key in app.state.idempotency:
            response.headers["idempotent-replay"] = "true"
            return app.state.idempotency[key]
        product = app.state.products.get(product_id)
        if not product:
            raise HTTPException(status_code=404, detail="product not found")
        product["stock"] += body.quantity
        STOCK.labels(product_id).set(product["stock"])
        RESERVATIONS.labels("released").inc()
        log.info("stock released", extra={"product_id": product_id, "quantity": body.quantity})
        remember(key, dict(product))
        return product

    def _reserve(product_id: str, body: ReserveRequest) -> dict:
        product = app.state.products.get(product_id)
        if not product:
            RESERVATIONS.labels("not_found").inc()
            raise HTTPException(status_code=404, detail="product not found")
        if product["stock"] < body.quantity:
            RESERVATIONS.labels("out_of_stock").inc()
            log.warning("out of stock", extra={"product_id": product_id, "requested": body.quantity, "stock": product["stock"]})
            raise HTTPException(status_code=409, detail="insufficient stock")
        product["stock"] -= body.quantity
        STOCK.labels(product_id).set(product["stock"])
        RESERVATIONS.labels("reserved").inc()
        log.info("stock reserved", extra={"product_id": product_id, "quantity": body.quantity, "stock_left": product["stock"]})
        return product

    return app


app = create_app()
