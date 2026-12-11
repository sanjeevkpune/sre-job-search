# Week 6: Resilience patterns and chaos engineering

> **Goal for Saturday:** a chaos experiment report: hypotheses, runs, findings, fixes and
> open actions, backed by real numbers. Plus a shop that survives a flaky, slow or dead dependency.

| | |
|---|---|
| **Branch** | `week-06` (built on `week-05`) |
| **New** | `shopcommon/resilience.py` (retry with full-jitter backoff + deadline budget, circuit breaker), catalog idempotency keys + `/release` (compensation), frontend stale-cache fallback, chart HPA/PDB/topology spread (`templates/resilience.yaml`), `chaos/` (runner, 6 experiments, Chaos Mesh objects, reports), `infra/envs/lab/fis.tf` (AWS FIS, off by default), alert `ShopCircuitBreakerOpen` + runbook, CI job `chaos` |
| **Changed** | orders → catalog calls: 0.8 s per attempt, 3 attempts, 2.7 s budget, breaker; frontend checkout handler no longer blocks the event loop; catalog stock scale knob `CATALOG_STOCK_SCALE` (compose: 100) |
| **Deliverable** | [chaos/reports/README.md](../../chaos/reports/README.md): 5 runs, 2 failed, 3 bugs fixed |
| **Runs free locally** | everything except the Chaos Mesh / FIS parts (those need the EKS lab or kind) |

## The idea in one picture

```
            user
              │  timeout 3 s
          frontend ──── catalog down? serve last-good product list (stale) ── graceful degradation
              │  timeout 3 s
            orders
              │  breaker ─ open? fail in ms, don't wait ─────────────────── circuit breaker
              │  retry ×3, jittered backoff, same Idempotency-Key ───────── retry + idempotency
              │  0.8 s per attempt, all done by 2.7 s ────────────────────── timeouts + deadline budget
            catalog ── order failed half-way? POST /release ─────────────── compensation (saga)

   chaos experiment:  steady state ─► hypothesis ─► inject ─► observe/abort ─► rollback ─► report
```

---

## Monday: failure modes and timeouts

**Study:** [tutorials/resilience-patterns.md](tutorials/resilience-patterns.md) sections 1–4.

1. Draw the call graph of the shop with each timeout on the arrows (frontend `UPSTREAM_TIMEOUT_S`,
   orders `CATALOG_TIMEOUT_S`, `CATALOG_CALL_BUDGET_S`). Check the rule: every caller waits
   longer than its callee's total budget.
2. Read `apps/shopcommon/shopcommon/resilience.py` top to bottom. Run its tests:
   `make chaos-test`.
3. Python REPL: `from shopcommon.resilience import backoff_delays; backoff_delays(6, 0.1, 2.0)`
   several times. Why random? (Answer in the tutorial: thundering herd.)

## Tuesday: retries, idempotency, circuit breaker

**Study:** [tutorials/resilience-patterns.md](tutorials/resilience-patterns.md) sections 5–9.

1. `make up` (or `make obs-up` for dashboards).
2. Idempotency by hand:
   ```bash
   curl -s -XPOST localhost:8001/products/p-101/reserve -H 'Idempotency-Key: demo-1' \
        -H 'content-type: application/json' -d '{"quantity":1}' -i | grep -i -E 'HTTP|replay|stock'
   # run it again: same body, header idempotent-replay: true, stock did NOT drop twice
   ```
3. Read `apps/orders/app/catalog_client.py`: why is `reserve` only retried when it has a key?
   Why does the breaker wrap the retry loop and not each attempt? (Hint: chaos finding F1.)
4. Read `place_order` in `apps/orders/app/main.py`: find the compensation (`release_reserved`).
   `cd apps/orders && pytest -q -k partial` shows it working.

## Wednesday: chaos experiments, locally

**Study:** [tutorials/chaos-engineering.md](tutorials/chaos-engineering.md).

1. Read `chaos/experiments/catalog-errors.yaml`. Write in your notes what you expect **before** running.
2. `make chaos-dry EXP=catalog-errors` then `make chaos EXP=catalog-errors`. Open the report in `chaos/reports/`.
3. `make chaos EXP=catalog-slow` and `make chaos EXP=catalog-down`. While they run, watch Grafana:
   Overview → Dependencies, `circuit_breaker_state`, `retries_total`, `frontend_degraded_responses_total`.
4. `make chaos EXP=postgres-pause`. This one has no fix yet: what would you change? (statement timeout, pool timeout, a queue.)
5. Reproduce finding F2 yourself: `git show week-05:apps/frontend/app/main.py | grep -A3 "async def place_order"`.

## Thursday: Kubernetes availability, Chaos Mesh, AWS FIS

**Study:** [tutorials/kubernetes-availability.md](tutorials/kubernetes-availability.md),
[tutorials/chaos-mesh.md](tutorials/chaos-mesh.md), [tutorials/aws-fis.md](tutorials/aws-fis.md).

1. `helm template x deploy/helm/sre-shop -f deploy/helm/sre-shop/values-lab.yaml | grep -A12 "kind: PodDisruptionBudget"` and the HPA. Why is `replicas` missing from the Deployments now?
2. On kind (free): `make kind-up kind-deploy chaos-mesh`, port-forward the frontend, then
   `make chaos EXP=k8s-pod-kill`. Watch `kubectl -n shop get pods -w`.
3. On EKS (costs money, `make up` first, `make down` after): deploy the shop, `make chaos-mesh`,
   run `k8s-network-delay`. Then `terraform -chdir=infra/envs/lab apply -var enable_fis=true` and
   `make fis-start` while the k8s-pod-kill probes run. How long until the node group replaces the nodes?
4. `kubectl drain <node> --ignore-daemonsets --delete-emptydir-data`: the PDB makes the drain wait. Then `kubectl uncordon`.

## Friday: interview practice

[interview-questions.md](interview-questions.md) out loud, then [troubleshooting.md](troubleshooting.md).

## Saturday: deliverable

Write your own version of [chaos/reports/README.md](../../chaos/reports/README.md) from your runs:
summary table, findings with evidence (numbers + metric names), fixes, open actions with owners.
Interviewers love "my experiment failed and here's what it found".

## Done when

- [ ] `make chaos-test` passes; CI `chaos` and `test` jobs are green
- [ ] You ran at least three local experiments and have their reports
- [ ] You can explain each of F1–F5 in two sentences
- [ ] You can draw breaker states and explain full-jitter backoff on a whiteboard
- [ ] Optional: one Chaos Mesh experiment on kind/EKS and one FIS run

## Files changed this week

```
apps/shopcommon/shopcommon/resilience.py     retry, backoff, deadline budget, circuit breaker
apps/orders/app/catalog_client.py            breaker around retries, idempotency keys, release()
apps/orders/app/main.py                      order id before reserve, compensation on failure
apps/catalog/app/main.py                     Idempotency-Key cache, POST /products/{id}/release, stock scale
apps/frontend/app/main.py                    stale product list fallback, run_in_threadpool for checkout
deploy/helm/sre-shop/templates/resilience.yaml   PDB + HPA; services.yaml topology spread
deploy/helm/sre-shop/files/prometheus/shop-alerts.yml   ShopCircuitBreakerOpen
chaos/                                       runner, experiments, Chaos Mesh, reports
infra/envs/lab/fis.tf                        AWS FIS node termination template (enable_fis)
```

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
