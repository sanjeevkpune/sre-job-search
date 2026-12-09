## Triage: catalog (SEV2 suggested)

**First alert:** 2026-12-14 10:00 UTC+05:30  **Alerts:** 7: SLOErrorBudgetBurn(frontend), ShopCircuitBreakerOpen(orders), ShopHighErrorRate(frontend), ShopHighErrorRate(orders), ShopHighLatency(frontend), ShopServiceDown(catalog), ShopTrafficAnomaly(orders)
**Likely root cause:** catalog. catalog is the deepest firing service; frontend, orders depend on it and alerted after it.

**Evidence:** catalog up=0; catalog restarts_1h=6; frontend error_ratio=48%; frontend p95_s=930 ms; orders error_ratio=62%; orders breaker=open

| Service | up | error_ratio | p95_s | restarts_1h | breaker |
|---|---|---|---|---|---|
| catalog | **0** | n/a | n/a | **6** | n/a |
| frontend | 1 | **48%** | **930 ms** | 0 | closed |
| orders | 1 | **62%** | 410 ms | 0 | **open** |

**Changes in the 2 h before:** 08:15 frontend: feature flag new-header on (lab-owner); 09:41 catalog: image 1.8.0 -> 1.9.0 (memory limit 128Mi -> 96Mi) (argo-cd); 09:58 all: Prometheus rule update shop-anomaly (argo-cd)
Suspect the latest change to catalog first: rolling it back is the fastest mitigation.

**Runbook:** `runbooks/ShopServiceDown.md`
- Triage: 1. Is the user-facing site up? `curl -s -o /dev/null -w '%{http_code}\n' https://<shop>/healthz`
- Triage: 2. Pods: `kubectl -n shop get pods -l app=<job> -o wide`
- Triage: 3. Recent change? `kubectl -n shop rollout history deploy/<job>`; Argo CD app history; `git log -3 deploy/`.
- Mitigate: CrashLoopBackOff after a deploy → roll back: revert the image-tag commit in Git (Argo CD syncs), or in an emergency `kubectl -n shop rollout undo deploy/<job>` with Argo auto-sync paused.
- Mitigate: Pending pods → node capacity: `kubectl describe pod`; scale the node group.
- Mitigate: All pods Running and Ready but target down → scrape problem (ServiceMonitor labels, port name `http`, NetworkPolicy). Not user-impacting: downgrade urgency.

_Triage bot: suggestions from alerts, metrics and the change log. A human decides._

## Triage: incidentbot (SEV3 suggested)

**First alert:** 2026-12-14 10:02 UTC+05:30  **Alerts:** 1: ShopMemoryNearLimit(incidentbot)
**Likely root cause:** incidentbot. only service alerting in this group.

**Evidence:** no check is out of range (check the alert itself)

| Service | up | error_ratio | p95_s | restarts_1h | breaker |
|---|---|---|---|---|---|
| incidentbot | 1 | 0% | 20 ms | 0 | closed |

**Changes in the 2 h before:** 09:58 all: Prometheus rule update shop-anomaly (argo-cd)

**Runbook:** `runbooks/ShopMemoryNearLimit.md`
- Triage: 1. Growing steadily (leak) or a step (bigger workload, cache)? Graph `container_memory_working_set_bytes` over 24 h.
- Triage: 2. Recent deploy? A leak usually starts with a release: compare versions (`app_info`).
- Triage: 3. Other pods of the same service too? All pods = code/config; one pod = data or traffic skew.
- Mitigate: Approve the proposed rolling restart: `python3 scripts/inc.py remediations`, then `inc.py approve <id>`.
- Mitigate: If it's a new release: roll back (Argo CD).
- Mitigate: Real workload growth: raise the limit (and request) in the chart values, via Git.

_Triage bot: suggestions from alerts, metrics and the change log. A human decides._

## Triage: catalog (SEV3 suggested)

**First alert:** 2026-12-14 11:30 UTC+05:30  **Alerts:** 1: ShopHighLatency(catalog)
**Likely root cause:** catalog. only service alerting in this group.

**Evidence:** catalog up=0; catalog restarts_1h=6

| Service | up | error_ratio | p95_s | restarts_1h | breaker |
|---|---|---|---|---|---|
| catalog | **0** | n/a | n/a | **6** | n/a |

**Changes in the 2 h before:** 09:41 catalog: image 1.8.0 -> 1.9.0 (memory limit 128Mi -> 96Mi) (argo-cd); 09:58 all: Prometheus rule update shop-anomaly (argo-cd)
Suspect the latest change to catalog first: rolling it back is the fastest mitigation.

**Runbook:** `runbooks/ShopHighLatency.md`
- Triage: 1. One route or all routes? One route → that code path or its dependency. All routes → saturation.
- Triage: 2. Saturation (USE): CPU near request/limit? **CPU throttling ratio** > 25%? Memory near limit? In-flight requests rising?
- Triage: 3. Dependency latency panel: is catalog or postgres slow?
- Mitigate: Throttled → raise CPU limit or remove it (keep requests), or scale out.
- Mitigate: Dependency slow → see that dependency; consider shorter timeouts so failures are fast (week 6).
- Mitigate: Traffic spike → scale out.

_Triage bot: suggestions from alerts, metrics and the change log. A human decides._

