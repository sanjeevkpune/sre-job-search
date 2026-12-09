"""Liveness and readiness endpoints.

/healthz  -> liveness: "is the process alive?" Never checks dependencies.
/readyz   -> readiness: "can I take traffic?" Runs the service's checks.
"""
from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter
from fastapi.responses import JSONResponse

Check = Callable[[], bool]


def health_router(checks: dict[str, Check] | None = None) -> APIRouter:
    checks = checks or {}
    router = APIRouter(tags=["health"])

    @router.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @router.get("/readyz")
    def readyz():
        results = {}
        for name, fn in checks.items():
            try:
                results[name] = bool(fn())
            except Exception:  # a failing check must not crash the endpoint
                results[name] = False
        ok = all(results.values())
        return JSONResponse({"status": "ok" if ok else "not-ready", "checks": results}, status_code=200 if ok else 503)

    return router
