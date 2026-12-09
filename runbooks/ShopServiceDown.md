# ShopServiceDown

| | |
|---|---|
| **Severity** | page |
| **Dashboard** | sre-shop / Overview → "Targets up" |

## What it means
Prometheus cannot scrape a service instance for 2 minutes. Either the pod/container is gone, it is not answering HTTP, or the network/scrape config is broken.

## Triage
1. Is the user-facing site up? `curl -s -o /dev/null -w '%{http_code}\n' https://<shop>/healthz`
2. Pods: `kubectl -n shop get pods -l app=<job> -o wide`
3. Recent change? `kubectl -n shop rollout history deploy/<job>`; Argo CD app history; `git log -3 deploy/`.

## Mitigate
- CrashLoopBackOff after a deploy → roll back: revert the image-tag commit in Git (Argo CD syncs), or in an emergency `kubectl -n shop rollout undo deploy/<job>` with Argo auto-sync paused.
- Pending pods → node capacity: `kubectl describe pod`; scale the node group.
- All pods Running and Ready but target down → scrape problem (ServiceMonitor labels, port name `http`, NetworkPolicy). Not user-impacting: downgrade urgency.

## Diagnose
`kubectl -n shop describe pod <pod>`, `kubectl -n shop logs <pod> --previous`, events sorted by time.

## Escalate
Not resolved in 15 minutes, or more than one service down → declare an incident (week 7 process).
