"""Fault injection for drills and chaos experiments.

Lets you make a service slow or failing on purpose, so you can practise finding
the problem with dashboards, logs and traces (week 4) and test resilience (week 6).

Configure at start-up with environment variables:
    FAULT_LATENCY_MS=1500        extra delay added to matching requests
    FAULT_LATENCY_RATE=0.3       fraction of matching requests that get the delay (default 1.0)
    FAULT_ERROR_RATE=0.2         fraction of matching requests that return 500
    FAULT_ROUTE=/products/{product_id}/reserve   only this route template (default: all)

or at runtime (protected by ADMIN_TOKEN; disabled when it is unset):
    curl -X PUT localhost:8001/admin/faults -H "x-admin-token: $ADMIN_TOKEN" \
         -H 'content-type: application/json' -d '{"latency_ms": 1500, "latency_rate": 0.5}'
    curl -X DELETE localhost:8001/admin/faults -H "x-admin-token: $ADMIN_TOKEN"
"""
from __future__ import annotations

import asyncio
import logging
import os
import random

from fastapi import APIRouter, Header, HTTPException
from prometheus_client import Gauge
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from .metrics import get_metrics, route_template

log = logging.getLogger("faults")
# Week 8: a fault left on after a drill is a real incident waiting to happen.
# Alert ShopFaultInjectionLeftOn watches this; the incident bot can clear it automatically.
FAULT_ACTIVE = Gauge("fault_injection_active", "1 while injected faults are configured",
                     registry=get_metrics().registry)


class FaultConfig(BaseModel):
    latency_ms: int = Field(0, ge=0, le=60000)
    latency_rate: float = Field(1.0, ge=0, le=1)
    error_rate: float = Field(0.0, ge=0, le=1)
    route: str | None = None

    @classmethod
    def from_env(cls) -> FaultConfig:
        return cls(
            latency_ms=int(os.getenv("FAULT_LATENCY_MS", "0")),
            latency_rate=float(os.getenv("FAULT_LATENCY_RATE", "1.0")),
            error_rate=float(os.getenv("FAULT_ERROR_RATE", "0")),
            route=os.getenv("FAULT_ROUTE") or None,
        )

    @property
    def active(self) -> bool:
        return self.latency_ms > 0 or self.error_rate > 0


class FaultMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, holder: dict):
        super().__init__(app)
        self.holder = holder

    async def dispatch(self, request: Request, call_next):
        cfg: FaultConfig = self.holder["config"]
        path = request.url.path
        if not cfg.active or path.startswith("/admin") or path in ("/healthz", "/readyz", "/metrics"):
            return await call_next(request)
        if cfg.route and route_template(request) != cfg.route:
            return await call_next(request)
        if cfg.latency_ms and random.random() < cfg.latency_rate:
            await asyncio.sleep(cfg.latency_ms / 1000)
        if cfg.error_rate and random.random() < cfg.error_rate:
            log.error("injected fault", extra={"fault": "error", "path": path})
            return JSONResponse({"detail": "injected fault"}, status_code=500)
        return await call_next(request)


def install_faults(app) -> dict:
    holder = {"config": FaultConfig.from_env()}
    FAULT_ACTIVE.set(1 if holder["config"].active else 0)
    if holder["config"].active:
        log.warning("fault injection active at start-up", extra=holder["config"].model_dump())
    app.add_middleware(FaultMiddleware, holder=holder)

    router = APIRouter(prefix="/admin", tags=["admin"])

    def check(token: str | None):
        expected = os.getenv("ADMIN_TOKEN")
        if not expected or token != expected:
            raise HTTPException(status_code=403, detail="admin disabled or bad token")

    @router.get("/faults")
    def get_faults(x_admin_token: str | None = Header(None)):
        check(x_admin_token)
        return holder["config"]

    @router.put("/faults")
    def set_faults(cfg: FaultConfig, x_admin_token: str | None = Header(None)):
        check(x_admin_token)
        holder["config"] = cfg
        FAULT_ACTIVE.set(1 if cfg.active else 0)
        log.warning("fault injection changed", extra=cfg.model_dump())
        return cfg

    @router.delete("/faults")
    def clear_faults(x_admin_token: str | None = Header(None)):
        check(x_admin_token)
        holder["config"] = FaultConfig()
        FAULT_ACTIVE.set(0)
        log.warning("fault injection cleared")
        return holder["config"]

    app.include_router(router)
    return holder
