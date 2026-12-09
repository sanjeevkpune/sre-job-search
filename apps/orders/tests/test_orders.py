import httpx
import pytest
from app.catalog_client import CatalogClient
from app.main import create_app
from fastapi.testclient import TestClient

PRODUCTS = {"p-1": {"id": "p-1", "name": "Thing", "price": 10.0, "stock": 3}}


def fake_catalog_handler(request: httpx.Request) -> httpx.Response:
    """Pretends to be the catalog service."""
    path = request.url.path
    if path == "/healthz":
        return httpx.Response(200, json={"status": "ok"})
    pid = path.split("/")[2]
    product = PRODUCTS.get(pid)
    if product is None:
        return httpx.Response(404, json={"detail": "not found"})
    if path.endswith("/reserve"):
        import json
        qty = json.loads(request.content)["quantity"]
        if qty > product["stock"]:
            return httpx.Response(409, json={"detail": "insufficient stock"})
        return httpx.Response(200, json={**product, "stock": product["stock"] - qty})
    return httpx.Response(200, json=product)


def failing_handler(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused", request=request)


def make_client(handler=fake_catalog_handler) -> TestClient:
    catalog = CatalogClient("http://catalog", transport=httpx.MockTransport(handler))
    return TestClient(create_app(database_url="sqlite://", catalog=catalog))


def test_ready_checks_database():
    r = make_client().get("/readyz")
    assert r.status_code == 200
    assert r.json()["checks"] == {"database": True}


def test_place_and_fetch_order():
    c = make_client()
    r = c.post("/orders", json={"items": [{"product_id": "p-1", "quantity": 2}]})
    assert r.status_code == 201
    order = r.json()
    assert order["total"] == 20.0
    assert c.get(f"/orders/{order['id']}").json()["id"] == order["id"]
    assert len(c.get("/orders").json()) == 1


@pytest.mark.parametrize(
    "items,status",
    [
        ([{"product_id": "nope", "quantity": 1}], 404),
        ([{"product_id": "p-1", "quantity": 5}], 409),
        ([], 422),
        ([{"product_id": "p-1", "quantity": 0}], 422),
    ],
)
def test_order_errors(items, status):
    assert make_client().post("/orders", json={"items": items}).status_code == status


def test_catalog_down_returns_503_not_500():
    r = make_client(failing_handler).post("/orders", json={"items": [{"product_id": "p-1", "quantity": 1}]})
    assert r.status_code == 503
    assert "retry" in r.json()["detail"]


def test_unknown_order_404():
    assert make_client().get("/orders/doesnotexist").status_code == 404


def test_metrics_count_dependency_failures():
    c = make_client(failing_handler)
    c.post("/orders", json={"items": [{"product_id": "p-1", "quantity": 1}]})
    body = c.get("/metrics").text
    assert 'dependency_requests_total{dependency="catalog",outcome="ConnectError",service="orders"}' in body
    assert 'orders_total{result="dependency_failed"}' in body
    assert 'status="503"' in body


def test_trace_context_is_propagated_to_catalog():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["traceparent"] = request.headers.get("traceparent")
        return fake_catalog_handler(request)

    make_client(handler).post("/orders", json={"items": [{"product_id": "p-1", "quantity": 1}]})
    assert seen["traceparent"] and seen["traceparent"].startswith("00-")


def test_metrics_exemplars_in_openmetrics():
    c = make_client()
    c.post("/orders", json={"items": [{"product_id": "p-1", "quantity": 1}]})
    body = c.get("/metrics", headers={"accept": "application/openmetrics-text"}).text
    assert '# {trace_id="' in body


# ---------------------------------------------------------------- week 6: resilience
class FlakyCatalog:
    """Fails the first `fail_times` calls with 503, then behaves; records what it saw."""

    def __init__(self, fail_times=0, exc=None):
        self.fail_times, self.exc = fail_times, exc
        self.calls, self.keys, self.released, self.stock = 0, [], [], {"p-1": 3, "p-2": 0}
        self.applied = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        import json
        self.calls += 1
        if self.calls <= self.fail_times:
            if self.exc:
                raise self.exc("boom", request=request)
            return httpx.Response(503, json={"detail": "busy"})
        path = request.url.path
        pid = path.split("/")[2] if path.startswith("/products/") else None
        key = request.headers.get("idempotency-key")
        if path.endswith("/release"):
            self.released.append((pid, json.loads(request.content)["quantity"], key))
            self.stock[pid] += json.loads(request.content)["quantity"]
            return httpx.Response(200, json={"id": pid, "name": pid, "price": 10.0, "stock": self.stock[pid]})
        if path.endswith("/reserve"):
            self.keys.append(key)
            qty = json.loads(request.content)["quantity"]
            if key in self.applied:
                return self.applied[key]
            if qty > self.stock[pid]:
                return httpx.Response(409, json={"detail": "insufficient stock"})
            self.stock[pid] -= qty
            resp = httpx.Response(200, json={"id": pid, "name": pid, "price": 10.0, "stock": self.stock[pid]})
            self.applied[key] = resp
            return resp
        return httpx.Response(200, json={"status": "ok"})


def resilient_client(handler, **kw) -> TestClient:
    catalog = CatalogClient("http://catalog", transport=httpx.MockTransport(handler), backoff_base=0.0, **kw)
    return TestClient(create_app(database_url="sqlite://", catalog=catalog))


def test_transient_5xx_is_retried_and_order_succeeds():
    cat = FlakyCatalog(fail_times=2)
    r = resilient_client(cat).post("/orders", json={"items": [{"product_id": "p-1", "quantity": 1}]})
    assert r.status_code == 201
    assert cat.calls == 3
    assert len(set(cat.keys)) == 1, "every retry must reuse the same idempotency key"
    assert cat.stock["p-1"] == 2


def test_retries_are_capped():
    cat = FlakyCatalog(fail_times=100)
    r = resilient_client(cat, attempts=3).post("/orders", json={"items": [{"product_id": "p-1", "quantity": 1}]})
    assert r.status_code == 503
    assert cat.calls == 3


def test_4xx_is_not_retried():
    cat = FlakyCatalog()
    r = resilient_client(cat).post("/orders", json={"items": [{"product_id": "p-2", "quantity": 1}]})
    assert r.status_code == 409
    assert cat.calls == 1


def test_partial_failure_releases_reserved_stock():
    cat = FlakyCatalog()
    items = [{"product_id": "p-1", "quantity": 2}, {"product_id": "p-2", "quantity": 1}]
    r = resilient_client(cat).post("/orders", json={"items": items})
    assert r.status_code == 409
    assert cat.stock["p-1"] == 3, "the p-1 reservation must be compensated"
    assert cat.released[0][0] == "p-1" and cat.released[0][2] == cat.keys[0]


def test_circuit_opens_and_fails_fast():
    from shopcommon.resilience import CircuitBreaker
    cat = FlakyCatalog(fail_times=10_000, exc=httpx.ConnectError)
    breaker = CircuitBreaker("orders", "catalog", min_calls=4, window=4, reset_timeout=60)
    c = resilient_client(cat, breaker=breaker, attempts=1)
    for _ in range(4):
        assert c.post("/orders", json={"items": [{"product_id": "p-1", "quantity": 1}]}).status_code == 503
    before = cat.calls
    for _ in range(5):
        assert c.post("/orders", json={"items": [{"product_id": "p-1", "quantity": 1}]}).status_code == 503
    assert cat.calls == before, "open circuit must not call catalog"
    assert breaker.state == "open"
    assert 'circuit_breaker_state{dependency="catalog",service="orders"} 2.0' in c.get("/metrics").text
