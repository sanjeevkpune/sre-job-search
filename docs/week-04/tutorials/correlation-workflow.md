# Tutorial: The debugging workflow: metrics → traces → logs

Metrics tell you **that** something is wrong and **how much**. Traces tell you **where** in the request path. Logs tell you **why**. A good investigation moves between them without copy-pasting ids.

## The workflow

```
1. DETECT     alert fires / panel turns red                      (Prometheus, Alertmanager)
2. SCOPE      which service? which route? since when? all pods?  (RED dashboards, by route, by instance)
3. CHANGES    what changed at that time?                         (deploy annotations, Argo CD history, CloudTrail)
4. LOCATE     open an example request                            (exemplar dot → trace, or TraceQL search)
5. EXPLAIN    read the slow/failed span and its logs             (span attributes, exception event, "Logs for this span")
6. CONFIRM    is this the common case, not one odd request?      (TraceQL aggregate, LogQL rate, span metrics)
7. MITIGATE   rollback / scale / disable feature / fail over     (runbook)
8. RECORD     timeline + evidence for the postmortem             (week 7)
```

## Worked example: slow stock reservations

Injected fault: `make fault SVC_PORT=8001 BODY='{"latency_ms":1200,"latency_rate":0.5,"route":"/products/{product_id}/reserve"}'`

1. **Detect.** Overview dashboard: frontend p95 rises to about 1.3 s. (After 10 minutes, `ShopHighLatency` goes pending, then fires.)
2. **Scope.** p95 by service: frontend and orders are slow, catalog p95 also high. Service detail for `catalog`, "p95 by route": only `/products/{product_id}/reserve`. `/products` is fast. So browsing works, buying is slow.
3. **Changes.** No deploy annotation. Not a release.
4. **Locate.** On the orders latency panel click an exemplar dot near 1.2 s → Tempo trace. Or TraceQL: `{ resource.service.name = "catalog" && name = "catalog.reserve" && duration > 1s }`.
5. **Explain.** In the waterfall: frontend 1.25 s → orders 1.24 s → catalog server span `POST /products/{product_id}/reserve` 1.21 s, but the child `catalog.reserve` span is only 1 ms. The time is spent **before** the handler runs, i.e. in middleware or the framework, not in business logic. "Logs for this span" on catalog shows `fault injection changed` warning at the start time. Root cause found.
   In real life the same pattern (server span long, handler span short) points at things like lock contention, a thread pool or connection pool exhausted, or GC pauses.
6. **Confirm.** `{ resource.service.name = "catalog" && name = "catalog.reserve" } | avg(duration)` is tiny, while the server span average is large; about half the reserve requests are slow (`latency_rate` 0.5).
7. **Mitigate.** `make fault-clear` (in real life: roll back, or restart the bad pod).

Time from alert to cause in this example: about 4 minutes with correlation, versus grepping logs on several hosts.

## Useful questions while investigating

- Is it **all requests** or a **subset** (one route, one product, one pod, one AZ, one customer tier)? Subsets point to data or instance problems.
- Is it **latency** or **errors**? Latency often turns into errors via timeouts upstream.
- Who **called** whom? Errors in orders may be catalog's fault (`dependency_requests_total{outcome}` tells you instantly).
- Did it start at a **change**?
- Is the problem **getting worse**? (Rate of change matters for escalation.)

## Anti-patterns

- Starting with logs and grepping everything: slow, and you only see what someone thought to log.
- Looking only at averages: hides the tail.
- Debugging before mitigating during a user-facing incident.
- Trusting one trace: always confirm with aggregates.
