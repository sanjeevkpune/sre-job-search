# Week 6 troubleshooting scenarios

### 1. Checkout fails although catalog only has a few errors (breaker keeps opening)
- `circuit_breaker_transitions_total{to="open"}` increasing; `dependency_requests_total{outcome="circuit_open"}` > 0.
- Is the breaker counting attempts instead of calls? (chaos finding F1; fixed in `catalog_client.py`.)
- Thresholds too tight for the traffic: `CB_MIN_CALLS` too low means 3 failures out of 5 calls open it. Raise `CB_MIN_CALLS` or the window.
- Are 4xx counted as failures? They must not be.

### 2. One slow route makes the whole service slow
- Symptom: p95 rises on routes that don't touch the slow dependency (chaos finding F2).
- Look for blocking calls inside `async def` handlers: sync HTTP clients, `time.sleep`, sync DB drivers, CPU-heavy code.
- Shared pools: one `httpx.Client` connection pool for all upstreams; uvicorn with a single worker; a DB pool exhausted by the slow path.
- Fix: `def` handlers or `run_in_threadpool`, separate pools/limits per upstream, more workers.

### 3. Users get 503/504 from the gateway while the backend logs success
- Timeout inversion: the backend (with retries) runs longer than the caller's timeout (finding F3). Compare `UPSTREAM_TIMEOUT_S` with `CATALOG_CALL_BUDGET_S` and attempt timeouts.
- Also check ALB idle timeout (60 s default) and ingress timeouts above the app.

### 4. Stock reserved twice for one order
- Retries without idempotency key, or a key that changes per attempt (must be generated once per logical operation).
- Multiple catalog replicas with per-pod idempotency caches: the retry hit another pod. Shared store needed.
- Check `catalog_reservations_total{outcome="replayed"}` and compare `reserved` vs `orders_total{result="placed"}`.

### 5. Stock "disappears" after failed orders
- Compensation didn't run or failed: search logs for `stock release failed, manual reconciliation needed`.
- An order failing on the DB write after all reservations: not compensated in this lab (open gap). Look for `placed` < `reserved`.

### 6. `run_experiment.py` stops with "steady state not met"
- The system is already unhealthy, or a probe expects the wrong status (`ok_status`). A sold-out product returns 409: include it in `ok_status` or raise `CATALOG_STOCK_SCALE`.
- A previous fault wasn't cleared: `make fault-clear`.

### 7. Experiment aborted immediately
- `abort_if.success_below` too strict for the fault you inject (e.g. a full outage experiment with an abort at 50%). Abort rules should protect users from *unexpected* harm, not from the effect you're testing: use a different probe for the abort rule.

### 8. Rollback failed, fault still active
- Runner prints `!! rollback step failed ... CHECK MANUALLY`. Manually: `make fault-clear`, `docker compose ... start catalog`, `docker compose ... unpause postgres`, delete the Chaos Mesh object, `aws fis stop-experiment`.
- Admin token wrong: compose uses `drill-token`; on Kubernetes `ADMIN_TOKEN` must be set for the fault API to work at all.

### 9. Chaos Mesh object created but no effect
- Namespace not annotated `chaos-mesh.org/inject=enabled` (filter enabled in values).
- Selector matches 0 pods: `kubectl -n shop describe podchaos ...` → events.
- chaos-daemon runtime/socket mismatch: check its logs on the target node.

### 10. `kubectl drain` hangs forever
- A PDB allows 0 disruptions: `kubectl get pdb -A`. Usually 1 replica with `minAvailable: 1`, or pods not Ready so the budget is already used up.
- Fix the cause (scale up, fix readiness). Don't delete the PDB in a hurry; if you must, know which service will go down.

### 11. HPA shows `<unknown>/70%`
- metrics-server missing: `kubectl get apiservice v1beta1.metrics.k8s.io`. Install the EKS add-on.
- Pods have no CPU request.
- Pods not Ready yet (HPA ignores them for a while after start).

### 12. HPA and Argo CD fight over replicas
- The Deployment manifest sets `replicas`; each sync resets it. The chart omits `replicas` when `resilience.autoscaling.enabled`. Otherwise use `ignoreDifferences` on `/spec/replicas` in the Argo Application.

### 13. FIS experiment fails at start
- Role missing permissions or trust: `aws fis get-experiment --id ...` → `state.reason`.
- Target resolved to nothing: wrong node group ARN (recreated cluster has new ARNs → re-apply Terraform).
- Stop-condition alarm already in ALARM: the experiment stops at once.

### 14. All replicas died together during node termination
- Both replicas were on the terminated node: `kubectl get pods -o wide`. Check `topologySpreadConstraints` are rendered and nodes span AZs (`-L topology.kubernetes.io/zone`).
- Not enough capacity on the surviving nodes: pods Pending until new nodes join. Size for N+1.

### 15. Retries hide a problem until it is big
- Error-based alerts stay quiet while `retries_total` climbs. Add a ticket alert on the retry rate relative to calls, and watch `dependency_requests_total` by outcome (it counts attempts).
