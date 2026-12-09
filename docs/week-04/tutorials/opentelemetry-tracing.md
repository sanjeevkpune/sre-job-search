# Tutorial: Distributed tracing with OpenTelemetry

## 1. Concepts

| Term | Meaning |
|---|---|
| **Trace** | the whole journey of one request through all services; identified by a 128-bit `trace_id` |
| **Span** | one unit of work in a trace (an HTTP request handled, an HTTP call made, a SQL query); has a name, start/end time, attributes, status, events, parent span id |
| **Root span** | the first span (here: frontend `POST /api/orders`) |
| **Span kind** | SERVER (incoming), CLIENT (outgoing), INTERNAL, PRODUCER/CONSUMER (queues) |
| **Context propagation** | passing trace_id + parent span id to the next service, in the W3C `traceparent` header: `00-<trace_id>-<span_id>-<flags>` |
| **Attributes** | key/values on a span: `http.request.method`, `http.response.status_code`, `db.system`, our `product.id`, `order.total` |
| **Resource** | who produced the span: `service.name`, `service.version`, `deployment.environment`, k8s pod … |
| **Sampling** | deciding which traces to keep (head: at the start; tail: after the trace completes) |
| **OTLP** | OpenTelemetry Protocol: the standard wire format (gRPC 4317, HTTP 4318) |

OpenTelemetry (OTel) is the vendor-neutral standard (CNCF) for traces, metrics and logs: APIs and SDKs for every language, auto-instrumentation libraries, the Collector, and semantic conventions for attribute names. Instrument once, send anywhere: Tempo, Jaeger, AWS X-Ray, Datadog, Honeycomb…

## 2. What our code does (`shopcommon/tracing.py`)

```python
provider = TracerProvider(resource=Resource.create({"service.name": service, ...}),
                          sampler=ParentBased(TraceIdRatioBased(ratio)))
provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))   # only if OTEL_EXPORTER_OTLP_ENDPOINT is set
FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,readyz,metrics")   # SERVER spans
HTTPXClientInstrumentor.instrument_client(client)    # CLIENT spans + injects traceparent
SQLAlchemyInstrumentor().instrument(engine=engine)   # one span per SQL statement
```

Plus manual spans where business context helps:

```python
with tracer.start_as_current_span("catalog.reserve") as span:
    span.set_attribute("product.id", product_id)
    span.set_attribute("reserve.quantity", body.quantity)
```

and recording failures on the current span:

```python
span.record_exception(exc)
span.set_status(trace.Status(trace.StatusCode.ERROR, "catalog unavailable"))
```

Configuration is all standard OTel environment variables, so it works the same in compose and Kubernetes:

| Variable | Our use |
|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://otel-collector:4318` (compose), collector Service (k8s) |
| `OTEL_TRACES_SAMPLER_RATIO` | our own: head-sampling ratio (default 1.0) |
| `OTEL_SERVICE_NAME`, `OTEL_RESOURCE_ATTRIBUTES` | standard alternatives to setting the resource in code |

## 3. Correlation hooks we added

- **Logs:** `JsonFormatter` adds `trace_id` and `span_id` from the active span to every line.
- **Metrics:** the latency histogram records an **exemplar** `{trace_id=...}` with each observation. Prometheus stores them (`--enable-feature=exemplar-storage`, scraping the OpenMetrics format), and Grafana draws them as dots on latency graphs that link to the trace.

## 4. Sampling

| | Head sampling | Tail sampling |
|---|---|---|
| Where | SDK, at the root span | Collector, after all spans arrive |
| Decision based on | trace id (random) | the whole trace: errors, latency, attributes |
| Cost | cheapest: unsampled spans are never created/sent | every span is sent to the collector; it needs memory to buffer |
| Risk | may drop the one error trace you need | collector must see all spans of a trace (use a load-balancing exporter with several collectors) |

Our setup: head 100 % in the lab (`ParentBased` so child services follow the root's decision), tail sampling in the collector keeps all errors, all > 500 ms, and 25 % of the rest. Production often runs head 10–20 % + tail sampling.

## 5. Auto vs manual instrumentation

- **Auto** (instrumentation libraries, or the zero-code agent `opentelemetry-instrument python app.py`, or the OTel Operator injecting it in Kubernetes): HTTP servers/clients, DB drivers, queues. Fast coverage.
- **Manual**: business operations and attributes (`order.id`, `product.id`, `customer.tier`). This is what turns a trace from "an HTTP call happened" into "checkout for a gold customer stalled reserving product p-101".

## 6. Reading a trace waterfall

1. Total duration of the root span = what the user waited.
2. Find the longest bar on the critical path; is it the service's own work (gap between child spans) or a child call?
3. Errors: red spans, `status = error`, exception events with stack traces.
4. Fan-out: many sequential identical spans (N+1 queries, item-by-item calls: our orders reserves stock one item at a time).
5. Attributes and resource: which pod, which version, which product.

## 7. Common problems

| Symptom | Cause |
|---|---|
| Each service shows a separate trace | propagation broken: client not instrumented, a proxy strips `traceparent`, or mixed propagators (B3 vs W3C) |
| No spans at all | endpoint unset/wrong, exporter can't reach collector (check app logs for exporter errors), sampler ratio 0 |
| Spans arrive late | BatchSpanProcessor exports every few seconds: normal |
| Trace has gaps (missing service) | that service samples differently: use `ParentBased` everywhere |
| Health checks flood traces | exclude them (`excluded_urls`) |
| Too much data / cost | sampling, drop noisy spans in the collector (`filter` processor) |
