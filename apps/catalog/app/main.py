"""catalog: product list, prices and stock."""
from __future__ import annotations

import copy
import os

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from shopcommon.health import health_router
from shopcommon.logging import setup_logging
from shopcommon.middleware import RequestLogMiddleware

from .data import PRODUCTS

SERVICE = "catalog"
VERSION = os.getenv("APP_VERSION", "dev")
log = setup_logging(SERVICE, os.getenv("LOG_LEVEL", "INFO"))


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
    app.add_middleware(RequestLogMiddleware)
    app.include_router(health_router({"products_loaded": lambda: bool(app.state.products)}))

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
    def reserve(product_id: str, body: ReserveRequest) -> dict:
        product = app.state.products.get(product_id)
        if not product:
            raise HTTPException(status_code=404, detail="product not found")
        if product["stock"] < body.quantity:
            log.warning("out of stock", extra={"product_id": product_id, "requested": body.quantity, "stock": product["stock"]})
            raise HTTPException(status_code=409, detail="insufficient stock")
        product["stock"] -= body.quantity
        log.info("stock reserved", extra={"product_id": product_id, "quantity": body.quantity, "stock_left": product["stock"]})
        return product

    return app


app = create_app()
