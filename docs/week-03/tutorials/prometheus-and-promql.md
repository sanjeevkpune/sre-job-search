# Tutorial: Prometheus and PromQL

## 1. How Prometheus works

- **Pull model:** Prometheus scrapes `http://target/metrics` every `scrape_interval` (15 s here). Targets come from static config (compose) or service discovery (Kubernetes via ServiceMonitors).
- Every scrape also produces `up{job, instance}` (1 = scrape worked) and `scrape_duration_seconds`.
- Data goes into a local **TSDB** (time-series database): blocks of 2 h, compacted later, deleted after `retention`.
- **Rules** run every `evaluation_interval`: recording rules write new series; alert rules send alerts to Alertmanager.
- Not built for: long-term storage across clusters (use Thanos, Mimir, Amazon Managed Service for Prometheus), event logs, 100 % accurate billing counts.

## 2. Data model

A **time series** = metric name + set of labels → stream of (timestamp, float value).

```
http_requests_total{service="orders", method="POST", route="/orders", status="201"}  1532
└── metric name ──┘ └──────────────────── labels ─────────────────────────────┘     value
```

Every unique label combination is a separate series. **Cardinality** = number of series. Each costs memory (~3–5 KB in the head block). A label with user IDs, order IDs or raw URLs can create millions of series and take Prometheus down. This is the #1 Prometheus production incident.

## 3. Metric types

| Type | Behaviour | Use for | Query with |
|---|---|---|---|
| **Counter** | only goes up (resets to 0 on restart) | requests, errors, bytes | `rate()`, `increase()` never raw |
| **Gauge** | up and down | in-flight requests, stock, memory, queue length | raw value, `avg_over_time`, `delta` |
| **Histogram** | counts observations into buckets `le` (less or equal) + `_sum` + `_count` | latency, sizes | `histogram_quantile()` |
| **Summary** | quantiles computed in the client | rare; can't be aggregated across instances | avoid for services |

Histogram series in our app:
```
http_request_duration_seconds_bucket{service="orders",route="/orders",le="0.1"}  940
http_request_duration_seconds_bucket{...,le="0.3"}  995
http_request_duration_seconds_bucket{...,le="+Inf"} 1000
http_request_duration_seconds_sum{...}   61.2
http_request_duration_seconds_count{...} 1000
```
Read: 940 of 1000 requests took ≤ 100 ms. Buckets are chosen around SLO thresholds (0.1, 0.3, 1 s) so "% of requests under 300 ms" is exact in week 5.

## 4. Selectors and range vectors

```promql
http_requests_total{service="orders", status=~"5.."}     # =, !=, =~ regex, !~
http_requests_total{route!="/metrics"}
http_requests_total[5m]                                  # range vector: all samples in last 5 m
http_requests_total offset 1d                            # same time yesterday
```

## 5. Functions you must know

| Function | Meaning |
|---|---|
| `rate(c[5m])` | per-second average increase over 5 m, handles counter resets. Use for graphs and alerts. |
| `irate(c[5m])` | instant rate from the last two samples: spiky; only for fast-moving graphs |
| `increase(c[1h])` | total increase over 1 h (= rate × seconds) |
| `sum by (label) (...)` / `without (label)` | aggregate, keep/drop labels |
| `avg`, `max`, `min`, `count`, `topk(5, ...)`, `quantile(0.9, ...)` | aggregations |
| `histogram_quantile(0.95, sum by (le, service) (rate(x_bucket[5m])))` | p95 from histogram. **Keep `le` in the `by`.** |
| `avg_over_time(g[10m])`, `max_over_time` | over time, for gauges |
| `absent(up{job="orders"})` | 1 if the series doesn't exist: alerts on "metric disappeared" |
| `predict_linear(disk_free[6h], 4*3600)` | where it will be in 4 h: "disk full soon" alerts |
| `clamp_min`, `label_replace`, `vector(0)` | utilities |

**Rule: `rate` first, then `sum`.** `sum(rate(x[5m]))` is correct; `rate(sum(x)[5m])` breaks on counter resets.

**Window size:** at least 4× the scrape interval (15 s → `[1m]` minimum). Larger windows are smoother but slower to react: `[5m]` reacts in a few minutes.

## 6. Operators

```promql
# error ratio = errors / total; vector matching on identical labels after the sums
sum by (service) (rate(http_requests_total{status=~"5.."}[5m]))
  /
sum by (service) (rate(http_requests_total[5m]))

# comparison filters: only show series above threshold
service:http_errors:ratio_rate5m > 0.05

# and / or / unless: combine conditions (used to require minimum traffic in alerts)
service:http_errors:ratio_rate5m > 0.05 and service:http_requests:rate5m > 0.1
```

When label sets differ, use `on(labels)` / `ignoring(labels)` and `group_left` for many-to-one joins, e.g. attach the version from `app_info`:
```promql
sum by (service) (rate(http_requests_total[5m])) * on(service) group_left(version) app_info
```

## 7. Recording rules

Pre-compute expensive or frequently used queries (`shop-recording.yml`). Benefits: fast dashboards, consistent definitions between dashboards and alerts, and cheap long-range queries. Naming: `level:metric:operations`, e.g. `service:http_errors:ratio_rate5m`.

## 8. PromQL cookbook for the shop

```promql
# Golden signals for the whole shop (frontend is the user's view)
service:http_requests:rate5m{service="frontend"}
service:http_errors:ratio_rate5m{service="frontend"}
service:http_request_duration_seconds:p95_5m{service="frontend"}

# Top 5 slowest routes (p95)
topk(5, histogram_quantile(0.95, sum by (service, route, le) (rate(http_request_duration_seconds_bucket[5m]))))

# Percentage of requests faster than 300 ms (exact, because 0.3 is a bucket)
sum(rate(http_request_duration_seconds_bucket{service="frontend",le="0.3"}[5m]))
  / sum(rate(http_request_duration_seconds_count{service="frontend"}[5m]))

# Which dependency is failing and how?
sum by (service, dependency, outcome) (rate(dependency_requests_total{outcome!="success"}[5m]))

# Requests per status code class
sum by (service) (rate(http_requests_total{status=~"4.."}[5m]))

# Orders per minute and conversion (orders / product page views)
shop:orders_placed:rate5m * 60
shop:orders_placed:rate5m / sum(rate(http_requests_total{service="frontend",route="/api/products/{product_id}"}[5m]))

# Which version is running where
app_info

# Cardinality check: series per metric (top 10)
topk(10, count by (__name__) ({__name__=~".+"}))

# Kubernetes (kube-prometheus-stack)
sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="shop"}[5m]))
sum by (pod) (container_memory_working_set_bytes{namespace="shop", container!=""})
kube_deployment_status_replicas_available{namespace="shop"} / kube_deployment_spec_replicas{namespace="shop"}
increase(kube_pod_container_status_restarts_total{namespace="shop"}[1h]) > 0
```

## 9. Operating Prometheus

- `promtool check config prometheus.yml`, `promtool check rules`, `promtool test rules`
- Reload without restart: `curl -X POST localhost:9090/-/reload` (needs `--web.enable-lifecycle`)
- Status pages: Targets, Rules, TSDB status (cardinality), Runtime info
- Self-metrics to alert on: `prometheus_tsdb_head_series`, `prometheus_rule_evaluation_failures_total`, `prometheus_notifications_dropped_total`, scrape failures
