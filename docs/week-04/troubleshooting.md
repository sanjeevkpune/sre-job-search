# Week 4 troubleshooting scenarios

### 1. No traces in Tempo at all
- **Check in order:** app env `OTEL_EXPORTER_OTLP_ENDPOINT` (compose: `docker compose exec orders env | grep OTEL`); app logs for `Failed to export`; collector logs; collector metrics `otelcol_receiver_accepted_spans` vs `otelcol_exporter_sent_spans`; Tempo `/ready`.
- **Common causes:** endpoint has a path (`/v1/traces` is appended automatically for the generic variable: don't add it), gRPC port 4317 used with the HTTP exporter (use 4318), collector not on the same network.

### 2. Each service appears as a separate trace
- **Cause:** context not propagated. Client not instrumented (`instrument_httpx` missing), a proxy strips headers, or a different propagator (B3) on one side.
- **Check:** `test_trace_context_is_propagated_to_catalog`; log the incoming `traceparent` header in the downstream service.

### 3. Traces exist but logs show no trace_id
- **Cause:** log written outside an active span (background thread, startup), or the logging middleware runs outside the tracing middleware.
- **Check:** `test_logs_carry_trace_id`. Our FastAPI instrumentation wraps the whole middleware stack, so request logs are inside the server span.

### 4. "Open trace" link from Loki does nothing
- **Cause:** derived field misconfigured; `trace_id` not in structured metadata (Alloy `stage.structured_metadata` missing) or `allow_structured_metadata: false` in Loki.
- **Check:** in Explore, expand a log line: is `trace_id` listed under fields?

### 5. Exemplar dots don't appear on latency graphs
- Prometheus needs `--enable-feature=exemplar-storage`, must scrape OpenMetrics (it asks by default; our `/metrics` honours the Accept header), and the panel needs "Exemplars" enabled in the query options. Only histograms observed inside a span carry exemplars.

### 6. Loki: `max entry age` / `entry too far behind`
- Alloy replaying old container logs after a restart, or clock skew. Usually harmless on first start; otherwise tune `reject_old_samples_max_age`.

### 7. Loki: `Maximum active stream limit exceeded`
- **Cause:** high-cardinality label added in Alloy (pod IP, path, trace_id as label).
- **Fix:** keep labels to service/namespace/level/env; move the rest to structured metadata or line content.

### 8. Alloy shows no targets
- Compose: Docker socket not mounted or permission denied. Kubernetes: RBAC for pod discovery, or the `keep` relabel rules filter everything (namespace regex, node name). Open the Alloy UI (port 12345) → `discovery.relabel` → output.

### 9. Collector OOMKilled
- Tail sampling buffers traces for `decision_wait`. High traffic × wait = memory. Add/raise `memory_limiter`, reduce `decision_wait`, scale with the `loadbalancing` exporter in front.

### 10. Tempo service graph empty
- metrics-generator not enabled or cannot remote-write: Prometheus needs `--web.enable-remote-write-receiver`. Check Tempo logs for remote write errors and query `traces_service_graph_request_total` in Prometheus.

### 11. Traces show huge gaps between spans
- Un-instrumented work (CPU, waiting for a pool), or clock skew between hosts (spans appear shifted). Use NTP/chrony; on AWS, the Amazon Time Sync Service is the default.

### 12. Too much trace data / cost climbing
- Lower head sampling, keep tail-sampling for errors/slow, drop health-check spans (`excluded_urls`, collector `filter` processor), and cut noisy SQL spans (e.g. `connect`).

### 13. Fault admin API returns 403
- `ADMIN_TOKEN` not set in that container (it is set only in the observability compose override) or wrong header `x-admin-token`.

### 14. Mystery drill: faults survive restarts?
- No: runtime faults live in memory. `docker compose restart <svc>` clears them (and catalog stock). Environment-variable faults (`FAULT_*`) persist until removed from the config.
