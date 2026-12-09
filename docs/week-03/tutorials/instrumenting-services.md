# Tutorial: Instrumenting services (golden signals, RED, USE)

## 1. Three ways to decide what to measure

| Method | Signals | Apply to |
|---|---|---|
| **Four golden signals** (Google SRE book) | latency, traffic, errors, saturation | any user-facing system |
| **RED** (Tom Wilkie) | Rate, Errors, Duration | request-driven services: our frontend, catalog, orders |
| **USE** (Brendan Gregg) | Utilisation, Saturation, Errors | resources: CPU, memory, disk, network, connection pools, queues |

Use RED for every service and USE for every resource it runs on. Add **business metrics** (orders placed, revenue) because the most important failures are sometimes invisible at the HTTP layer.

## 2. What our code exports

| Metric | Type | Labels | Signal |
|---|---|---|---|
| `http_requests_total` | counter | service, method, route, status | Rate, Errors |
| `http_request_duration_seconds` | histogram | service, method, route | Duration |
| `http_requests_in_progress` | gauge | service | Saturation hint |
| `dependency_requests_total` | counter | service, dependency, outcome | outbound errors |
| `dependency_request_duration_seconds` | histogram | service, dependency | outbound latency |
| `app_info` | gauge (=1) | service, version | which version runs (deploy markers) |
| `catalog_stock_units` | gauge | product_id | business |
| `catalog_reservations_total` | counter | outcome | business |
| `orders_total` | counter | result | business |
| `orders_revenue_total` | counter | | business |

## 3. Design rules applied in `shopcommon/metrics.py`

1. **Route template, not raw path**: `/products/{product_id}`, never `/products/p-100`. Unknown paths share `route="unmatched"`.
2. **Bounded labels only**: method, status, route, service, outcome. Never user IDs, order IDs, emails, full URLs, error messages.
3. **Status as a label on one counter**, not separate success/error counters, so `errors / total` is one query.
4. **Histogram buckets match SLO thresholds** (0.1, 0.3, 1 s).
5. **Health and metrics endpoints are excluded** from RED: probes would distort latency and rate.
6. **Measure outbound calls** (`track_dependency`) with a typed outcome (`ConnectError`, `ReadTimeout`, `http_5xx`): it tells you immediately *how* a dependency fails.
7. **Middleware in a shared library**: every service gets identical metrics, so dashboards and alerts work for any service with `{service="$service"}`.

## 4. Client library basics (Python `prometheus_client`)

```python
from prometheus_client import Counter, Histogram, Gauge

ORDERS = Counter("orders_total", "Orders by result", ["result"])
ORDERS.labels("placed").inc()

LAT = Histogram("work_seconds", "Work latency", buckets=(0.1, 0.3, 1, 3))
with LAT.time():
    do_work()

QUEUE = Gauge("queue_depth", "Items waiting")
QUEUE.set(len(queue))
```

Multi-process servers (gunicorn with several workers) need `prometheus_client`'s multiprocess mode; uvicorn with one worker per pod (our setup) does not. Scale with pods, not workers.

## 5. Naming conventions

- `snake_case`, unit suffix in base units: `_seconds`, `_bytes`, `_total` for counters.
- Prefix with the domain: `orders_`, `catalog_`, `http_`.
- Don't put the label value in the name (`http_requests_500_total` ✗).

## 6. Saturation for our stack

| Resource | Utilisation | Saturation | Errors |
|---|---|---|---|
| Pod CPU | `rate(container_cpu_usage_seconds_total)` / request | CPU throttling ratio | |
| Pod memory | working set / limit | near limit → OOM risk | `OOMKilled` restarts |
| Node | node-exporter CPU/mem/disk | load average, PSI | |
| Postgres | `pg_stat_activity_count` / `max_connections` | waiting queries | `pg_stat_database_xact_rollback` |
| Request handling | in-flight requests | queueing latency | 503s |

## 7. Exercise: instrument a new feature

Add `frontend_page_views_total`:
```python
from prometheus_client import Counter
from shopcommon.metrics import get_metrics
PAGE_VIEWS = Counter("frontend_page_views_total", "Index page views", registry=get_metrics().registry)
...
@app.get("/")
def index():
    PAGE_VIEWS.inc()
    return FileResponse(STATIC / "index.html")
```
Test it in `tests/test_frontend.py` by calling `/` then checking `/metrics`.
