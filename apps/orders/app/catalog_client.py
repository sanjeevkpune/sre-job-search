"""HTTP client for the catalog service, with the week-6 resilience patterns.

  timeout          every call (week 2)
  deadline budget  per-attempt timeout 0.8 s; no new attempt after 1.9 s, so the whole call
                   ends by ~2.7 s, inside the frontend's 3 s timeout (chaos run: catalog-slow)
  retry            up to 3 attempts with exponential backoff + full jitter, only for
                   transient errors, and only for safe calls (GET, or POST with an Idempotency-Key)
  circuit breaker  after >=50% failed calls (after retries) in the last 20, fail fast for 10 s
"""
from __future__ import annotations

import httpx
from shopcommon.config import env_float, env_int
from shopcommon.metrics import Metrics, get_metrics, track_dependency
from shopcommon.resilience import CircuitBreaker, CircuitOpenError, retry
from shopcommon.tracing import instrument_httpx


class CatalogError(Exception):
    """Catalog unreachable, returned 5xx, or circuit open."""


class ProductNotFound(Exception):
    pass


class OutOfStock(Exception):
    pass


def _transient(exc: BaseException) -> bool:
    return isinstance(exc, CatalogError)


class CatalogClient:
    def __init__(self, base_url: str, timeout: float = 0.8, transport: httpx.BaseTransport | None = None,
                 metrics: Metrics | None = None, breaker: CircuitBreaker | None = None,
                 attempts: int | None = None, backoff_base: float | None = None):
        self._client = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)
        instrument_httpx(self._client)  # child span per call + traceparent header to catalog
        self._metrics = metrics or get_metrics()
        self.breaker = breaker or CircuitBreaker(
            "orders", "catalog",
            failure_threshold=env_float("CB_FAILURE_THRESHOLD", 0.5),
            min_calls=env_int("CB_MIN_CALLS", 10),
            reset_timeout=env_float("CB_RESET_TIMEOUT_S", 10.0),
        )
        self.attempts = attempts or env_int("CATALOG_RETRY_ATTEMPTS", 3)
        self.backoff_base = backoff_base if backoff_base is not None else env_float("CATALOG_RETRY_BASE_S", 0.1)
        # Total time we may spend on one logical call. Must be below the caller's timeout.
        self.start_by = max(0.0, env_float("CATALOG_CALL_BUDGET_S", 2.7) - timeout)

    def _once(self, method: str, path: str, **kwargs) -> httpx.Response:
        """One HTTP attempt. Network errors and 5xx become CatalogError (retryable)."""
        with track_dependency(self._metrics, "orders", "catalog") as call:
            try:
                resp = self._client.request(method, path, **kwargs)
            except httpx.HTTPError as exc:  # timeouts, connection refused, DNS
                call["outcome"] = type(exc).__name__
                raise CatalogError(f"catalog unreachable: {exc.__class__.__name__}") from exc
            if resp.status_code >= 500:
                call["outcome"] = "http_5xx"
                raise CatalogError(f"catalog returned {resp.status_code}")
            return resp

    def _request(self, method: str, path: str, safe_to_retry: bool, **kwargs) -> httpx.Response:
        """Circuit breaker around the WHOLE retry loop: the breaker sees one result per
        logical call (what the user experiences), not one per attempt. Counting attempts
        made the breaker trip at a 30% error rate in chaos run 1 (chaos/reports/)."""
        try:
            self.breaker.before_call()
        except CircuitOpenError as exc:
            with track_dependency(self._metrics, "orders", "catalog") as call:
                call["outcome"] = "circuit_open"
            raise CatalogError(str(exc)) from exc
        try:
            if safe_to_retry:
                resp = retry(lambda: self._once(method, path, **kwargs), retryable=_transient,
                             attempts=self.attempts, base=self.backoff_base, service="orders", dependency="catalog",
                             start_by=self.start_by)
            else:
                resp = self._once(method, path, **kwargs)
        except BaseException as exc:
            self.breaker.record(isinstance(exc, CatalogError))  # 4xx-style errors don't count
            raise
        self.breaker.record(False)  # 2xx and 4xx: catalog is healthy
        return resp

    def get_product(self, product_id: str) -> dict:
        resp = self._request("GET", f"/products/{product_id}", safe_to_retry=True)
        if resp.status_code == 404:
            raise ProductNotFound(product_id)
        resp.raise_for_status()
        return resp.json()

    def reserve(self, product_id: str, quantity: int, idempotency_key: str | None = None) -> dict:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        resp = self._request("POST", f"/products/{product_id}/reserve", safe_to_retry=bool(idempotency_key),
                             json={"quantity": quantity}, headers=headers)
        if resp.status_code == 404:
            raise ProductNotFound(product_id)
        if resp.status_code == 409:
            raise OutOfStock(product_id)
        resp.raise_for_status()
        return resp.json()

    def release(self, product_id: str, quantity: int, idempotency_key: str) -> None:
        resp = self._request("POST", f"/products/{product_id}/release", safe_to_retry=True,
                             json={"quantity": quantity}, headers={"Idempotency-Key": idempotency_key})
        resp.raise_for_status()

    def ping(self) -> bool:
        return self._request("GET", "/healthz", safe_to_retry=False).status_code == 200
