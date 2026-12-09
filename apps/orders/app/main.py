"""orders: places orders. Calls catalog for price + stock, stores orders in a DB."""
from __future__ import annotations

import os
import uuid

from fastapi import Depends, FastAPI, HTTPException, Request
from opentelemetry import trace
from prometheus_client import Counter
from pydantic import BaseModel, Field
from shopcommon.config import env, env_float
from shopcommon.faults import install_faults
from shopcommon.health import health_router
from shopcommon.logging import setup_logging
from shopcommon.metrics import get_metrics, instrument, track_dependency
from shopcommon.middleware import RequestLogMiddleware
from shopcommon.tracing import instrument_fastapi, instrument_sqlalchemy, setup_tracing

from .catalog_client import CatalogClient, CatalogError, OutOfStock, ProductNotFound
from .db import Order, db_ok, make_engine, make_session_factory

SERVICE = "orders"
VERSION = os.getenv("APP_VERSION", "dev")
log = setup_logging(SERVICE, os.getenv("LOG_LEVEL", "INFO"))
tracer = setup_tracing(SERVICE, VERSION)

_registry = get_metrics().registry
ORDERS = Counter("orders_total", "Orders by result", ["result"], registry=_registry)
REVENUE = Counter("orders_revenue_total", "Sum of order totals (USD)", registry=_registry)


class OrderItem(BaseModel):
    product_id: str
    quantity: int = Field(gt=0, le=10)


class OrderRequest(BaseModel):
    items: list[OrderItem] = Field(min_length=1, max_length=20)


def create_app(database_url: str | None = None, catalog: CatalogClient | None = None) -> FastAPI:
    database_url = database_url or env("DATABASE_URL", "sqlite:///./orders.db")
    catalog = catalog or CatalogClient(env("CATALOG_URL", "http://localhost:8001"), timeout=env_float("CATALOG_TIMEOUT_S", 2.0))

    engine = make_engine(database_url)
    instrument_sqlalchemy(engine)  # one span per SQL statement
    session_factory = make_session_factory(engine)

    app = FastAPI(title="orders", version=VERSION)
    app.state.catalog = catalog
    app.add_middleware(RequestLogMiddleware)
    metrics = instrument(app, SERVICE, VERSION)
    install_faults(app)
    instrument_fastapi(app)
    # Readiness checks only what this service owns (its DB). If catalog is down,
    # orders stays Ready and returns a clean 503 per request instead of vanishing
    # from the load balancer.
    app.include_router(health_router({"database": lambda: db_ok(engine)}))

    def get_catalog(request: Request) -> CatalogClient:
        return request.app.state.catalog

    @app.get("/")
    def root() -> dict:
        return {"service": SERVICE, "version": VERSION}

    @app.post("/orders", status_code=201)
    def place_order(body: OrderRequest, cat: CatalogClient = Depends(get_catalog)) -> dict:
        span = trace.get_current_span()
        span.set_attribute("order.item_count", len(body.items))
        lines, total = [], 0.0
        try:
            for item in body.items:
                product = cat.reserve(item.product_id, item.quantity)
                line_total = round(product["price"] * item.quantity, 2)
                lines.append(
                    {"product_id": item.product_id, "quantity": item.quantity, "unit_price": product["price"], "line_total": line_total}
                )
                total += line_total
        except ProductNotFound as exc:
            ORDERS.labels("unknown_product").inc()
            raise HTTPException(status_code=404, detail=f"unknown product {exc}") from exc
        except OutOfStock as exc:
            ORDERS.labels("out_of_stock").inc()
            raise HTTPException(status_code=409, detail=f"out of stock: {exc}") from exc
        except CatalogError as exc:
            ORDERS.labels("dependency_failed").inc()
            span.record_exception(exc)
            span.set_status(trace.Status(trace.StatusCode.ERROR, "catalog unavailable"))
            log.error("catalog call failed", extra={"error": str(exc)})
            raise HTTPException(status_code=503, detail="catalog unavailable, please retry") from exc

        order = Order(id=uuid.uuid4().hex[:12], items=lines, total=round(total, 2))
        with track_dependency(metrics, SERVICE, "postgres"), session_factory() as session:
            session.add(order)
            session.commit()
        ORDERS.labels("placed").inc()
        REVENUE.inc(order.total)
        span.set_attribute("order.id", order.id)
        span.set_attribute("order.total", order.total)
        log.info("order placed", extra={"order_id": order.id, "total": order.total, "lines": len(lines)})
        return order.to_dict()

    @app.get("/orders/{order_id}")
    def get_order(order_id: str) -> dict:
        with session_factory() as session:
            order = session.get(Order, order_id)
            if not order:
                raise HTTPException(status_code=404, detail="order not found")
            return order.to_dict()

    @app.get("/orders")
    def list_orders(limit: int = 20) -> list[dict]:
        with session_factory() as session:
            rows = session.query(Order).order_by(Order.created_at.desc()).limit(min(limit, 100)).all()
            return [o.to_dict() for o in rows]

    return app


app = create_app() if os.getenv("ORDERS_SKIP_AUTOCREATE") != "1" else None
