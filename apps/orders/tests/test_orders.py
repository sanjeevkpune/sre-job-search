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
