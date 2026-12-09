"""HTTP client for the catalog service.

Every outbound call has an explicit timeout. A call without a timeout is how one
slow dependency turns into a full outage (threads pile up waiting forever).
"""
from __future__ import annotations

import httpx


class CatalogError(Exception):
    """Catalog unreachable or returned 5xx."""


class ProductNotFound(Exception):
    pass


class OutOfStock(Exception):
    pass


class CatalogClient:
    def __init__(self, base_url: str, timeout: float = 2.0, transport: httpx.BaseTransport | None = None):
        self._client = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            resp = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:  # timeouts, connection refused, DNS
            raise CatalogError(f"catalog unreachable: {exc.__class__.__name__}") from exc
        if resp.status_code >= 500:
            raise CatalogError(f"catalog returned {resp.status_code}")
        return resp

    def get_product(self, product_id: str) -> dict:
        resp = self._request("GET", f"/products/{product_id}")
        if resp.status_code == 404:
            raise ProductNotFound(product_id)
        resp.raise_for_status()
        return resp.json()

    def reserve(self, product_id: str, quantity: int) -> dict:
        resp = self._request("POST", f"/products/{product_id}/reserve", json={"quantity": quantity})
        if resp.status_code == 404:
            raise ProductNotFound(product_id)
        if resp.status_code == 409:
            raise OutOfStock(product_id)
        resp.raise_for_status()
        return resp.json()

    def ping(self) -> bool:
        return self._request("GET", "/healthz").status_code == 200
