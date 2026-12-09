# Tutorial: The OpenTelemetry Collector and Grafana Tempo

## 1. The Collector

A single binary that **receives** telemetry, **processes** it and **exports** it, configured as pipelines:

```yaml
receivers:  [otlp]                                          # in: OTLP gRPC 4317 / HTTP 4318
processors: [memory_limiter, resource, tail_sampling, batch] # order matters
exporters:  [otlp/tempo]                                     # out
```

| Processor | Why |
|---|---|
| `memory_limiter` | refuses data before the collector OOMs; always first |
| `resource` | add/overwrite resource attributes (env, cluster) centrally |
| `k8sattributes` (k8s) | adds pod, namespace, node, deployment names to spans using the Kubernetes API |
| `tail_sampling` | keep errors, slow traces and a share of the rest |
| `batch` | fewer, larger export requests; always last before exporters |
| `filter`, `transform`, `attributes` | drop health checks, redact PII, rename attributes |

Distributions: **core** (few components) vs **contrib** (hundreds, used here), and vendor distributions such as **ADOT** (AWS Distro for OpenTelemetry) with X-Ray and CloudWatch exporters.

Deployment patterns:
- **Agent** (DaemonSet / sidecar): close to apps, cheap hop, adds host metadata.
- **Gateway** (Deployment): central processing, tail sampling, credentials for back ends. With several gateway replicas, tail sampling needs the `loadbalancing` exporter so all spans of a trace reach the same replica.

Health: the collector exposes its own metrics on `:8888` (we scrape them): watch `otelcol_receiver_refused_spans`, `otelcol_exporter_send_failed_spans`, `otelcol_processor_dropped_spans`, queue sizes.

## 2. Tempo

- Stores traces in object storage (S3 in production, local disk in the lab), indexed only by trace id plus columnar Parquet blocks for search. Cheap at scale.
- Query by **trace id**, or search with **TraceQL**.
- **metrics-generator** derives RED metrics per span (`traces_spanmetrics_*`) and the **service graph** (`traces_service_graph_request_total{client,server}`) and remote-writes them to Prometheus.

TraceQL basics:

```traceql
{ resource.service.name = "orders" }                          # spans from orders
{ duration > 1s }                                              # slow spans
{ status = error }                                             # failed spans
{ span.http.response.status_code >= 500 }
{ span.product.id = "p-101" && duration > 300ms }              # our manual attribute
{ resource.service.name = "frontend" } >> { status = error }   # error anywhere below a frontend span
{ resource.service.name = "orders" } | count() > 20            # traces with more than 20 orders spans
{ } | avg(duration) by (resource.service.name)                 # aggregate
```

Alternatives: Jaeger (CNCF, Elasticsearch/Cassandra or Badger storage), AWS X-Ray (managed; ADOT collector exports to it; integrates with CloudWatch ServiceLens/Application Signals), Zipkin, commercial APMs.

## 3. Grafana correlation settings (`provisioning/datasources/datasources.yml`)

| Setting | Effect |
|---|---|
| Prometheus `exemplarTraceIdDestinations` | exemplar dots on graphs open the trace in Tempo |
| Loki `derivedFields` (matcherType `label`, `trace_id`) | "Open trace" button on log lines |
| Tempo `tracesToLogsV2` | "Logs for this span" button: Loki query filtered by service and trace id |
| Tempo `tracesToMetrics` | jump from a span to the service's error ratio and p95 |
| Tempo `serviceMap` | service graph from metrics-generator data in Prometheus |

## 4. Troubleshooting the pipeline

1. App side: is `OTEL_EXPORTER_OTLP_ENDPOINT` set? Any exporter errors in app logs (`Failed to export batch`)?
2. Collector: `docker compose logs otel-collector`; `curl localhost:13133` (health); metrics on 8888: received vs refused vs exported spans.
3. Tempo: `docker compose logs tempo`; `curl localhost:3200/ready`; search by a trace id you saw in a log line.
4. Grafana: data source "Save & test".
