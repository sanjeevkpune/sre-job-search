# Tutorial: Structured logging and Grafana Loki

## 1. Why structured (JSON) logs

Plain text: `2026-12-09 10:01:02 ERROR order failed for p-101 after 2003ms`
Structured:  `{"ts":"…","level":"error","service":"orders","msg":"catalog call failed","error":"catalog unreachable: ReadTimeout","trace_id":"2cc6…","request_id":"7712…"}`

- Machines can filter on fields (`level="error"`, `duration_ms > 200`) without fragile regexes.
- Every line carries **correlation ids** (`trace_id`, `request_id`) so you can jump between logs, traces and other services.
- Consistent field names across services (our `shopcommon/logging.py`) make one query work everywhere.

Rules we follow:
1. Log to **stdout**, one JSON object per line. The platform collects it.
2. Fixed fields: `ts` (UTC ISO-8601), `level`, `service`, `logger`, `msg`. `msg` is a constant event name ("order placed"), details go in fields.
3. One request log line per request (middleware) with method, path, status, duration_ms, request_id.
4. Never log secrets, tokens, full card numbers or personal data. Mask at the source.
5. Levels mean something: `error` = someone may need to act; `warning` = unusual but handled; `info` = business events; `debug` = off in production.

## 2. Loki's design

Loki indexes **only labels**, not the log text. Log lines are compressed into chunks in object storage (S3). Queries first select streams by labels, then grep/parse the content.

- **Stream** = unique label set, e.g. `{service="orders", level="error", env="local"}`.
- **Labels must be low-cardinality**: service, namespace, level, env, cluster. Never trace_id, user_id, request path.
- **Structured metadata** (Loki 3): per-line key/values stored alongside the line but not indexed. Perfect for `trace_id`: queryable and linkable without exploding the index.

Compare: Elasticsearch/OpenSearch indexes every field (fast arbitrary search, expensive storage and operations). CloudWatch Logs Insights: managed, pay per GB scanned. Loki: cheap storage, fast when you know the labels, slower for "search everything for this string over 30 days".

## 3. Our collection pipeline

- **Docker Compose:** Alloy discovers containers via the Docker socket (`discovery.docker`), keeps only shop services, sets `service` from the compose service name, parses JSON, promotes `level` to a label and `trace_id` to structured metadata, pushes to Loki.
- **Kubernetes:** Alloy DaemonSet (`observability/k8s/alloy-values.yaml`) uses `discovery.kubernetes` + `loki.source.kubernetes`, labels with namespace/service/pod/container, same processing.

Promtail, the old Loki agent, reached end of life; Alloy replaces it (and can also collect metrics and traces). Fluent Bit and the OpenTelemetry Collector's `filelog` receiver are common alternatives.

## 4. LogQL

```logql
# stream selector (required): = != =~ !~
{service="orders"}
{service=~"orders|catalog", level="error"}

# line filters (fast, before parsing): |= contains, != not contains, |~ regex
{service="orders"} |= "catalog" != "healthz"

# parse JSON and filter on fields
{service="orders"} | json | msg="order placed" | total > 200

# reformat output
{service="orders"} | json | line_format "{{.ts}} {{.level}} {{.msg}} order={{.order_id}}"

# metrics from logs
sum by (service) (count_over_time({service=~".+"} | json | level="error" [5m]))
quantile_over_time(0.95, {service="frontend"} | json | msg="request" | unwrap duration_ms [5m]) by (path)
topk(5, sum by (path) (rate({service="frontend"} | json | status >= 500 [10m])))

# all lines of one trace across services (trace_id is structured metadata)
{service=~".+"} | trace_id="2cc6ffa6979a7199ba1c843b6d8d24a8"
```

## 5. Cost and retention

- Logs are usually the most expensive observability signal. Control volume at the source: no per-request debug logs in prod, sample noisy info logs, drop health-check logs (our middleware skips them).
- Retention by tenant/stream (`retention_period`), short for debug data, longer for audit.
- On AWS, CloudWatch Logs costs per GB ingested plus storage: set retention on every log group (default is "never expire").

## 6. Common problems

| Problem | Cause | Fix |
|---|---|---|
| `too many outstanding requests` / slow queries | huge time range or no label filter | narrow labels and time first |
| `max streams limit exceeded` | high-cardinality label (pod IP, path) | move it to structured metadata or drop it |
| `entry out of order` / `too far behind` | clock skew or replaying old logs | fix time sync; adjust `reject_old_samples` limits |
| No logs for a service | Alloy relabel `keep` regex, wrong label name | Alloy UI → component → targets |
| JSON fields missing | line isn't JSON (stack trace on multiple lines) | log exceptions inside the JSON (`exc` field, as ours does) |
