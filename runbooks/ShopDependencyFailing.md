# ShopDependencyFailing

| | |
|---|---|
| **Severity** | ticket |
| **Dashboard** | Overview → Dependencies |

## What it means
More than 10% of calls from one service to a dependency fail (timeout, refused, 5xx).

## Triage
1. Read the `outcome` label: `ConnectError` (nothing listening / DNS), `ReadTimeout` (slow), `http_5xx` (dependency erroring).
   `sum by (outcome) (rate(dependency_requests_total{service="<svc>",dependency="<dep>"}[5m]))`
2. Check the dependency's own health and alerts first: the cause is usually there.
3. Network: `kubectl -n shop run tmp --rm -it --image=curlimages/curl -- curl -sv http://<dep>/healthz`

## Mitigate
Fix the dependency. If it is Postgres: pod status, PVC, connections (`postgres-exporter` metrics `pg_stat_activity_count`).
