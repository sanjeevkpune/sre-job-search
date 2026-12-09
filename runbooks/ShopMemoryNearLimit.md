# ShopMemoryNearLimit

| | |
|---|---|
| **Severity** | ticket (automation proposes a restart, needs approval) |
| **Owner** | shop |
| **Dashboard** | Kubernetes / Compute Resources / Pod (kube-prometheus-stack) |
| **Automation** | incident-bot rule `restart-on-memory-leak` (mode: approval) |

## What it means
A container has used more than 90% of its memory limit for 15 minutes. If it reaches the limit
the kernel OOM-kills it (`OOMKilled`, restart, dropped in-flight requests).

## Triage
1. Growing steadily (leak) or a step (bigger workload, cache)? Graph `container_memory_working_set_bytes` over 24 h.
2. Recent deploy? A leak usually starts with a release: compare versions (`app_info`).
3. Other pods of the same service too? All pods = code/config; one pod = data or traffic skew.

## Mitigate
- Approve the proposed rolling restart: `python3 scripts/inc.py remediations`, then `inc.py approve <id>`.
  Manually: `kubectl -n shop rollout restart deploy/<service>`. PDB + maxUnavailable 0 keep it safe.
- If it's a new release: roll back (Argo CD).
- Real workload growth: raise the limit (and request) in the chart values, via Git.

## Diagnose
Heap profile in a staging copy, compare object counts between versions. Restarts only buy time:
open a ticket for the leak and link it here.
