# Week 4: Logs, traces and correlation

> **Goal for Saturday:** a short write-up, "How I found the failure in X minutes",
> where you go from an alert to the exact failing service, route and line of evidence
> (a trace id and a log line) using metrics → traces → logs in Grafana.

| | |
|---|---|
| **Branch** | `week-04` (built on `week-03`) |
| **New code** | `shopcommon/tracing.py` (OpenTelemetry), `shopcommon/faults.py` (fault injection + `/admin/faults`), trace ids in every log line, exemplars on latency histograms, manual spans with business attributes |
| **New config** | `observability/otel-collector`, `tempo`, `loki`, `alloy`; Grafana data sources with correlation; `observability/k8s/{loki,tempo,otel-collector,alloy}-values.yaml`; chart value `tracing.otlpEndpoint` |
| **New scripts** | `scripts/mystery-drill.sh`, `make fault`, `make fault-clear`, `make logging-tracing` |
| **Runs free locally** | `make obs-up`, `make load`, `./scripts/mystery-drill.sh start` |

## What you build

```
                      traceparent header (W3C) carries the trace id
 browser ─► frontend ───────────────► orders ───────────────► catalog
              │ spans (OTLP/HTTP)       │ spans + SQL spans      │ spans + "catalog.reserve"
              ▼                         ▼                        ▼
        ┌────────────── OpenTelemetry Collector ───────────────┐
        │ memory_limiter → resource → tail_sampling → batch     │──► Tempo ──► metrics-generator ─► Prometheus
        └───────────────────────────────────────────────────────┘     (traces)   (service graph, span metrics)

 stdout JSON logs {"msg":…, "trace_id":…} ─► Alloy (docker / k8s discovery) ─► Loki

 Grafana: Prometheus ◄─exemplar─► Tempo ◄─trace_id─► Loki     (click from any one to the others)
```

---

## Monday: structured logging and Loki

**Study:** [tutorials/logging-and-loki.md](tutorials/logging-and-loki.md).

1. `make obs-up` (now also starts Loki, Tempo, the collector and Alloy), then `make load RPS=5 DURATION=1800` in another terminal.
2. Grafana → Explore → Loki. Run:
   ```logql
   {service="orders"}
   {service="orders"} | json | level="error"
   {service=~"frontend|orders|catalog"} | json | msg="request" | duration_ms > 200
   sum by (service) (rate({service=~".+"} | json | level="error" [5m]))
   ```
3. Open http://localhost:12345 (Alloy UI) and look at the pipeline graph.
4. Answer: why is `trace_id` stored as structured metadata and not as a label?

## Tuesday: distributed tracing with OpenTelemetry

**Study:** [tutorials/opentelemetry-tracing.md](tutorials/opentelemetry-tracing.md).

1. Read `apps/shopcommon/shopcommon/tracing.py` and find where each service calls it.
2. Buy something in the shop, copy the `x-request-id`… then find the trace instead: Grafana → Explore → Tempo → Search → service `frontend`, span `POST /api/orders`.
3. In the waterfall identify: the frontend server span, the httpx client span, the orders server span, the `catalog.reserve` manual span with `product.id`, and the SQL `INSERT` span.
4. Run the unit tests and read the two new ones: `test_trace_context_is_propagated_to_catalog` and `test_logs_carry_trace_id`.

## Wednesday: Tempo, TraceQL and the collector

**Study:** [tutorials/tempo-and-collector.md](tutorials/tempo-and-collector.md).

1. TraceQL in Explore → Tempo:
   ```traceql
   { resource.service.name = "orders" && duration > 500ms }
   { span.product.id = "p-101" }
   { status = error }
   { resource.service.name = "frontend" } >> { resource.service.name = "catalog" && status = error }
   ```
2. Explore → Tempo → **Service Graph** tab: nodes and edges come from the metrics generator.
3. Read `observability/otel-collector/config.yaml`. Explain each processor. Make orders slow:
   `make fault SVC_PORT=8002 BODY='{"latency_ms":800,"latency_rate":0.1}'`. Count traces in Tempo for 5 minutes: all slow ones are kept (tail sampling), only ~25 % of fast ones. `make fault-clear`.

## Thursday: correlation: metrics → traces → logs

**Study:** [tutorials/correlation-workflow.md](tutorials/correlation-workflow.md).

1. Inject: `make fault SVC_PORT=8001 BODY='{"latency_ms":1200,"latency_rate":0.5,"route":"/products/{product_id}/reserve"}'`.
2. Follow the workflow in the tutorial: alert/dashboard → exemplar dot on the latency panel → trace → the slow span → "Logs for this span" → log lines.
3. Time yourself. Then `make fault-clear`.

## Friday: mystery drills

1. `./scripts/mystery-drill.sh start`. Find it. `./scripts/mystery-drill.sh reveal`.
2. Repeat 3 times. Each time write down: first signal you saw, the queries you ran, the trace id that proved it, time taken.
3. Read [troubleshooting.md](troubleshooting.md).

**On EKS (optional, costs money):** `make up addons monitoring logging-tracing`, sync the shop (values-lab sets `tracing.otlpEndpoint`), `make grafana`. `make down` after.

## Saturday: deliverable

Write `docs/week-04/my-investigation.md` (one page):

- [ ] The symptom and how you noticed it (alert or panel), with a screenshot
- [ ] Each step: what you looked at, what you concluded, how long it took
- [ ] The evidence: trace id, slow/failing span, matching log line
- [ ] Root cause in one sentence, and the fix
- [ ] Total time from first signal to root cause, and what would make it faster next time

This becomes a portfolio piece and a ready-made answer to "tell me about a time you debugged a production issue".

## Docs this week

- [tutorials/logging-and-loki.md](tutorials/logging-and-loki.md)
- [tutorials/opentelemetry-tracing.md](tutorials/opentelemetry-tracing.md)
- [tutorials/tempo-and-collector.md](tutorials/tempo-and-collector.md)
- [tutorials/correlation-workflow.md](tutorials/correlation-workflow.md)
- [interview-questions.md](interview-questions.md)
- [troubleshooting.md](troubleshooting.md)

**Next week:** turn "healthy" into numbers users agree with: SLIs, SLOs, error budgets and burn-rate alerts.

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
