# Week 4 interview questions with model answers

**1. What are the three pillars of observability, and is that framing enough?**
Metrics, logs and traces. Metrics are cheap aggregates for detection and trends; traces show the path and timing of individual requests across services; logs give detailed events and context. The framing is incomplete without correlation between them (shared trace ids, exemplars) and without profiles and events (deploys). Observability is the ability to answer new questions about the system without shipping new code.

**2. Monitoring vs observability?**
Monitoring checks known failure modes with predefined dashboards and alerts. Observability lets you investigate unknown ones by slicing high-cardinality, high-dimensional data (traces with attributes, structured logs). You need both.

**3. How does distributed tracing work across services?**
The first service creates a trace id and a root span. Each outgoing call carries the context in the W3C `traceparent` header; the next service continues the trace with child spans. Spans are exported (OTLP) to a collector and a back end like Tempo or X-Ray, which reassembles the tree by trace and parent ids.

**4. What is OpenTelemetry and why use it?**
The CNCF standard for generating and shipping telemetry: APIs, SDKs, auto-instrumentation, semantic conventions and the Collector. It avoids vendor lock-in: instrument once, change back ends by changing collector config.

**5. Head vs tail sampling?**
Head sampling decides at the start of a trace, randomly, in the SDK: cheap, but can drop the rare error trace. Tail sampling decides in the collector after seeing the whole trace, so it can keep all errors and slow traces and sample the rest; it costs collector memory and requires all spans of a trace to reach the same collector instance.

**6. How do you correlate logs with traces?**
Inject the trace and span ids into every log line (we do it in the JSON formatter), store trace_id as structured metadata in Loki, and configure Grafana derived fields and Tempo's traces-to-logs so you click between them. Exemplars connect metrics to traces.

**7. What are exemplars?**
Sample trace ids attached to metric observations (e.g. a latency histogram bucket). A dashboard shows them as points; clicking one opens a real request that contributed to that metric value, which connects aggregate symptoms to concrete evidence.

**8. Why not put trace_id or user_id as a Loki/Prometheus label?**
Labels are indexed and every unique combination creates a stream/series. Unbounded values explode the index, memory and cost. Use structured metadata in Loki, exemplars in Prometheus, and span attributes in traces for high-cardinality values.

**9. Loki vs Elasticsearch vs CloudWatch Logs?**
Loki indexes only labels and stores compressed chunks in object storage: cheap, fast when you filter by labels, slower for full-text search over long ranges. Elasticsearch indexes content: powerful search, higher cost and operational effort. CloudWatch Logs is managed and integrated with AWS, priced per GB ingested and scanned; set retention and use Logs Insights.

**10. A request is slow. Walk me through finding out why.**
Scope it with RED metrics (which service, route, subset, since when), check recent changes, open an exemplar or TraceQL-searched slow trace, find the longest span on the critical path, read its attributes and the service logs for that trace id, then confirm the pattern with aggregates (span metrics or TraceQL aggregation) before mitigating. I'd describe my week-4 write-up here with the actual times.

**11. The server span is 1.2 s but all its child spans add up to 20 ms. What does that tell you?**
The time is spent inside the service but outside instrumented operations: waiting for a thread/connection pool, lock contention, CPU throttling, GC pauses, synchronous un-instrumented work, or middleware. Next steps: saturation metrics (throttling, pool usage), profiling, and adding manual spans.

**12. What does the OpenTelemetry Collector add over sending directly to the back end?**
Decoupling (change back ends without redeploying apps), batching and retries, memory protection, tail sampling, enrichment (k8s attributes, environment), redaction of sensitive data, fan-out to several back ends, and one place to secure credentials.

**13. How would you roll out tracing in a company with 200 services?**
Start at the edge (gateway/frontends) and the most critical user journeys; use auto-instrumentation (OTel Operator injection in Kubernetes) for coverage; standardise propagation (W3C) and resource attributes; deploy collectors as agent + gateway; head-sample conservatively and tail-sample errors; add manual spans for business context in critical paths; train on-call on the workflow; measure MTTR before and after.

**14. Logging best practices you'd enforce?**
JSON to stdout, consistent field names, a constant `msg` plus fields, correlation ids, meaningful levels, no secrets or PII, no per-request debug logs in production, retention per data type, and logs as a supplement to metrics rather than a replacement.

**15. How do you keep observability costs under control?**
Drop or sample low-value data at the source and in the collector (health checks, debug logs, successful fast traces), control label cardinality, set retention per signal, use object storage back ends, and review the top contributors to volume monthly, the same way you would for a cloud bill.

**16. Tell me about a time you debugged a production issue.**
**Your story** (use your week-4 write-up structure): symptom → scope → evidence → root cause → mitigation → time taken → what you changed afterwards so the next time is faster.
