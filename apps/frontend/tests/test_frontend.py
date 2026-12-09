import httpx
from app.main import create_app
from fastapi.testclient import TestClient


def upstream(request: httpx.Request) -> httpx.Response:
    if request.url.host == "catalog" and request.url.path == "/products":
        return httpx.Response(200, json=[{"id": "p-1", "name": "Thing", "price": 1.0, "stock": 1}])
    if request.url.host == "orders" and request.method == "POST":
        return httpx.Response(201, json={"id": "o-1", "total": 1.0})
    return httpx.Response(404, json={"detail": "nope"})


def down(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectTimeout("timeout", request=request)


def client(handler=upstream) -> TestClient:
    return TestClient(create_app("http://catalog", "http://orders", transport=httpx.MockTransport(handler)))


def test_index_page_served():
    r = client().get("/")
    assert r.status_code == 200
    assert "sre-shop" in r.text


def test_products_proxied():
    assert client().get("/api/products").json()[0]["id"] == "p-1"


def test_order_proxied_with_status():
    r = client().post("/api/orders", json={"items": [{"product_id": "p-1", "quantity": 1}]})
    assert r.status_code == 201


def test_upstream_down_gives_503():
    r = client(down).get("/api/products")
    assert r.status_code == 503
    assert r.json()["detail"] == "catalog unavailable"


def test_metrics_endpoint_and_upstream_outcome():
    c = client(down)
    c.get("/api/products")
    body = c.get("/metrics").text
    assert 'dependency_requests_total{dependency="catalog",outcome="ConnectTimeout",service="frontend"}' in body


def test_product_list_served_stale_when_catalog_down():
    state = {"down": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if state["down"]:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json=[{"id": "p-1"}])

    c = TestClient(create_app("http://catalog", "http://orders", transport=httpx.MockTransport(handler)))
    assert c.get("/api/products").status_code == 200
    state["down"] = True
    r = c.get("/api/products")
    assert r.status_code == 200 and r.json() == [{"id": "p-1"}]
    assert r.headers["x-served-stale"] == "true"
    assert c.get("/api/products/p-1").status_code == 503  # no fallback for single items
