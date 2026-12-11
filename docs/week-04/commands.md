# Week 4 command reference: logs and traces (OpenTelemetry, Loki, Tempo)

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile` and `scripts/mystery-drill.sh`, plus the LogQL and TraceQL queries you type in Grafana.
Earlier weeks: [1](../week-01/commands.md), [2](../week-02/commands.md), [3](../week-03/commands.md).

- Local stack: `make obs-up` (shop + Prometheus + Grafana + Loki + Tempo + OTel Collector), then `make load`.
- The fault API needs the header `x-admin-token: drill-token` (lab only).

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make logging-tracing` | Installs Loki (logs), Tempo (traces), the OpenTelemetry Collector and Grafana Alloy (log shipper) on EKS, and adds them as Grafana data sources. | `helm repo add grafana ...`, `helm repo add open-telemetry ...`, `helm repo update`, then `helm upgrade --install` for `loki`, `tempo`, `otel-collector`, `alloy` in `monitoring`, and `kubectl apply -f observability/k8s/grafana-datasources.yaml` |
| `make fault` | Injects a fault (slowness or errors) into one local service. `SVC_PORT` picks the service (8080 frontend, 8001 catalog, 8002 orders); `BODY` is the fault as JSON. | `curl -s -X PUT localhost:<port>/admin/faults -H "x-admin-token: drill-token" -H 'content-type: application/json' -d '<BODY>'` |
| `make fault-clear` | Removes faults from all three services. | `curl -s -X DELETE localhost:<port>/admin/faults -H "x-admin-token: drill-token"` for ports 8080, 8001, 8002 |

Examples from the guide:

| Command | Effect |
|---|---|
| `make fault SVC_PORT=8002 BODY='{"latency_ms":800,"latency_rate":0.1}'` | 10% of orders requests get 800 ms slower. |
| `make fault SVC_PORT=8001 BODY='{"latency_ms":1200,"latency_rate":0.5,"route":"/products/{product_id}/reserve"}'` | Half of catalog's stock reservations get 1.2 s slower. Only that route. |
| `make load RPS=5 DURATION=1800` | 30 minutes of traffic so there are enough logs and traces to search. |
| `make up addons monitoring logging-tracing` | The full EKS setup for this week, in order. |

---

## 2. Mystery drill (`scripts/mystery-drill.sh`)

| Command | What it does |
|---|---|
| `./scripts/mystery-drill.sh start` | Picks a random hidden fault, injects it, and starts a timer. Find it using only Grafana. |
| `./scripts/mystery-drill.sh reveal` | Shows what the fault was and how long you took. |
| `./scripts/mystery-drill.sh clear` | Removes all faults. |

Inside, it uses the same calls as `make fault`: `curl -fsS -X PUT "localhost:<port>/admin/faults" -H "x-admin-token: ..."` to inject and `curl -fsS -X DELETE ...` to clear.

---

## 3. Checking the pipeline (troubleshooting)

| Command | What it does |
|---|---|
| `docker compose exec orders env \| grep OTEL` | Shows the OpenTelemetry settings a service runs with (`OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME`). Wrong ones mean no traces. |
| `docker compose restart <svc>` | Restarts a service after changing its environment. |
| `docker compose logs otel-collector` | Collector errors: rejected data, export failures to Tempo. |
| `curl localhost:13133` | The collector's health check endpoint. |
| `docker compose logs tempo` | Tempo errors (ingestion, storage). |
| `curl localhost:3200/ready` | Is Tempo ready to accept and serve traces? |

---

## 4. LogQL (Loki queries, in Grafana Explore)

| Query | What it shows |
|---|---|
| `{service="orders"}` | All orders logs. A stream selector in `{}` is required; it works like Prometheus labels (`=`, `!=`, `=~`, `!~`). |
| `{service=~"orders\|catalog", level="error"}` | Error lines from two services. |
| `{service="orders"} \|= "catalog" != "healthz"` | Line filters: contains "catalog", doesn't contain "healthz". They are fast because they run before parsing. `\|~` is a regex filter. |
| `{service="orders"} \| json \| msg="order placed" \| total > 200` | Parses JSON logs, then filters on fields. |
| `{service="orders"} \| json \| line_format "{{.ts}} {{.level}} {{.msg}} order={{.order_id}}"` | Reformats each line for reading. |
| `sum by (service) (count_over_time({service=~".+"} \| json \| level="error" [5m]))` | Error lines per service over 5 minutes: a metric made from logs. |
| `quantile_over_time(0.95, {service="frontend"} \| json \| msg="request" \| unwrap duration_ms [5m]) by (path)` | p95 duration per path, computed from log fields (`unwrap` turns a field into a number). |
| `topk(5, sum by (path) (rate({service="frontend"} \| json \| status >= 500 [10m])))` | The five paths with the most 5xx responses. |
| `{service=~".+"} \| trace_id="<trace-id>"` | Every log line of one request, across all services. This is the logs-to-traces link. |

## 5. TraceQL (Tempo queries, in Grafana Explore)

| Query | What it finds |
|---|---|
| `{ resource.service.name = "orders" }` | Spans from orders. |
| `{ duration > 1s }` | Slow spans. |
| `{ status = error }` | Failed spans. |
| `{ span.http.response.status_code >= 500 }` | Spans that returned a server error. |
| `{ span.product.id = "p-101" && duration > 300ms }` | Slow spans for one product, using a custom attribute the code adds. |
| `{ resource.service.name = "frontend" } >> { status = error }` | Traces where an error happened anywhere below a frontend span. `>>` means "descendant of". |
| `{ resource.service.name = "orders" } \| count() > 20` | Traces with more than 20 orders spans (a sign of an N+1 call pattern). |
| `{ } \| avg(duration) by (resource.service.name)` | Average span duration per service. |
