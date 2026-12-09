from app.main import create_app
from fastapi.testclient import TestClient


def client() -> TestClient:
    return TestClient(create_app())


def test_health_and_ready():
    c = client()
    assert c.get("/healthz").json() == {"status": "ok"}
    r = c.get("/readyz")
    assert r.status_code == 200
    assert r.json()["checks"]["products_loaded"] is True


def test_list_and_get_product():
    c = client()
    products = c.get("/products").json()
    assert len(products) >= 5
    first = products[0]
    assert c.get(f"/products/{first['id']}").json() == first


def test_unknown_product_404():
    assert client().get("/products/nope").status_code == 404


def test_reserve_reduces_stock_and_rejects_oversell():
    c = client()
    before = c.get("/products/p-101").json()["stock"]
    r = c.post("/products/p-101/reserve", json={"quantity": 2})
    assert r.status_code == 200
    assert r.json()["stock"] == before - 2
    r = c.post("/products/p-101/reserve", json={"quantity": 100})
    assert r.status_code == 409


def test_reserve_validates_quantity():
    assert client().post("/products/p-100/reserve", json={"quantity": 0}).status_code == 422


def test_request_id_header_is_returned():
    r = client().get("/products", headers={"x-request-id": "abc123"})
    assert r.headers["x-request-id"] == "abc123"
