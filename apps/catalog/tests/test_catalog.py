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


def test_metrics_use_route_templates_not_raw_paths():
    c = client()
    c.get("/products/p-100")
    c.get("/products/does-not-exist")
    body = c.get("/metrics").text
    assert 'route="/products/{product_id}"' in body
    assert "p-100\",service" not in body  # raw id must never become an HTTP label
    assert "http_request_duration_seconds_bucket" in body
    assert 'app_info{service="catalog"' in body


def test_business_metrics_track_reservations():
    c = client()
    c.post("/products/p-104/reserve", json={"quantity": 1})
    body = c.get("/metrics").text
    assert 'catalog_reservations_total{outcome="reserved"}' in body
    assert 'catalog_stock_units{product_id="p-104"}' in body


def test_injected_errors_and_admin_api(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "t0k")
    c = client()
    assert c.put("/admin/faults", json={"error_rate": 1.0}).status_code == 403  # no token
    r = c.put("/admin/faults", json={"error_rate": 1.0, "route": "/products"}, headers={"x-admin-token": "t0k"})
    assert r.status_code == 200
    assert c.get("/products").status_code == 500          # matching route fails
    assert c.get("/products/p-100").status_code == 200    # other routes unaffected
    assert c.get("/healthz").status_code == 200           # probes never affected
    assert "fault_injection_active 1.0" in c.get("/metrics").text
    c.delete("/admin/faults", headers={"x-admin-token": "t0k"})
    assert c.get("/products").status_code == 200
    assert "fault_injection_active 0.0" in c.get("/metrics").text


def test_injected_latency(monkeypatch):
    import time

    monkeypatch.setenv("FAULT_LATENCY_MS", "300")
    c = client()
    start = time.perf_counter()
    c.get("/products")
    assert time.perf_counter() - start >= 0.3


def test_logs_carry_trace_id(caplog):
    import logging

    from shopcommon.logging import JsonFormatter

    caplog.handler.setFormatter(JsonFormatter("catalog"))
    with caplog.at_level(logging.INFO, logger="http"):
        client().get("/products")
    lines = [line for line in caplog.text.splitlines() if '"msg": "request"' in line]
    # The request log line is written inside the server span, so it carries the trace id.
    assert lines and '"trace_id": "' in lines[-1]


def test_reserve_is_idempotent_with_key():
    c = TestClient(create_app())
    stock = c.get("/products/p-101").json()["stock"]
    h = {"Idempotency-Key": "order-1:0"}
    r1 = c.post("/products/p-101/reserve", json={"quantity": 1}, headers=h)
    r2 = c.post("/products/p-101/reserve", json={"quantity": 1}, headers=h)
    assert r1.json() == r2.json()
    assert r2.headers.get("idempotent-replay") == "true"
    assert c.get("/products/p-101").json()["stock"] == stock - 1


def test_release_returns_stock_once():
    c = TestClient(create_app())
    stock = c.get("/products/p-101").json()["stock"]
    h = {"Idempotency-Key": "order-2:0"}
    c.post("/products/p-101/reserve", json={"quantity": 2}, headers=h)
    c.post("/products/p-101/release", json={"quantity": 2}, headers=h)
    c.post("/products/p-101/release", json={"quantity": 2}, headers=h)
    assert c.get("/products/p-101").json()["stock"] == stock
    assert c.post("/products/nope/release", json={"quantity": 1}).status_code == 404
