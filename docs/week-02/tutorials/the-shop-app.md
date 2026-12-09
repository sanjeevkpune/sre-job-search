# Tutorial: The sre-shop code, file by file

You need to read the code you operate. This walks through it in the order a request flows.

## 1. Layout

```
apps/
├── Dockerfile               # builds any service: --build-arg SERVICE=<name>
├── shopcommon/shopcommon/   # shared library, installed into every image
│   ├── config.py            # env() helpers: config from environment variables (12-factor)
│   ├── logging.py           # JSON log formatter
│   ├── middleware.py        # one log line per request, x-request-id propagation
│   └── health.py            # /healthz (liveness) and /readyz (readiness with checks)
├── frontend/app/main.py     # page + /api/* gateway
├── catalog/app/main.py      # products and stock
└── orders/app/
    ├── main.py              # order placement
    ├── catalog_client.py    # HTTP client with timeouts and typed errors
    └── db.py                # SQLAlchemy model, engine (SQLite or Postgres)
```

## 2. A "Buy" click, step by step

1. Browser → `POST /api/orders` on **frontend**.
2. `RequestLogMiddleware` assigns `x-request-id` (or keeps the caller's).
3. `forward()` calls **orders** `POST /orders` with a 3 s timeout, passing the request id.
4. orders validates the body with Pydantic (`quantity` 1–10, 1–20 items). Bad input → **422** before any work.
5. For each item, `CatalogClient.reserve()` calls **catalog** `POST /products/{id}/reserve` with a 2 s timeout.
6. catalog decrements stock or returns **404** (unknown) / **409** (not enough stock).
7. orders writes the order to **Postgres** and returns **201**.
8. Each service logs one JSON line for its part; all share the same `request_id`.

## 3. Error handling is a reliability feature

`orders/app/catalog_client.py` converts every failure into one of three typed errors:

| Failure | Exception | HTTP status orders returns | Why this status |
|---|---|---|---|
| catalog says 404 | `ProductNotFound` | 404 | client's fault, don't retry |
| catalog says 409 | `OutOfStock` | 409 | business rule, don't retry |
| timeout, refused, DNS, catalog 5xx | `CatalogError` | **503** + "please retry" | dependency problem, retry is safe later |

A generic 500 would hide the cause and break SLO accounting (week 5): you want to tell "our bug" (500) from "dependency down" (503).

**Known weakness (fixed in week 6):** stock is reserved item by item. If item 2 fails, item 1's stock stays reserved. Real systems use a saga or an outbox pattern. Spotting this kind of issue is exactly what an SRE review of a design should do.

## 4. Health endpoints

```python
app.include_router(health_router({"database": lambda: db_ok(engine)}))
```

- `/healthz` always returns 200 while the process runs → liveness probe. It never checks dependencies.
- `/readyz` runs the checks → readiness probe. orders checks **its own database only**. If catalog is down, orders stays Ready and returns 503 per request. If orders checked catalog too, a catalog outage would remove every orders pod from the load balancer and turn a partial outage into a full one.

## 5. Configuration

All config comes from environment variables (`CATALOG_URL`, `DATABASE_URL`, `CATALOG_TIMEOUT_S`, `LOG_LEVEL`, `APP_VERSION`). In Kubernetes they come from the Helm values (plain env) and a Secret (`DATABASE_URL`). The same image runs in compose, kind and EKS.

## 6. Tests

- Each service tests itself in isolation. orders and frontend use `httpx.MockTransport` to fake their upstreams, including a **failing** upstream (`test_catalog_down_returns_503_not_500`).
- orders tests use in-memory SQLite. Postgres behaviour is checked by `make compose-up && make smoke`.
- Run: `make test`. CI runs the same.

## 7. Exercises

1. Add `GET /products?max_price=100` to catalog with a test.
2. Make the frontend pass `x-request-id` back to the browser and show it in the error message (support teams love this: users can quote the id).
3. Find the bug class in section 3 and write down two ways to fix it.
