# Right-sizing Kubernetes requests and limits

## Why requests decide cost

The scheduler places pods by **requests**, not usage. Nodes are bought to fit the sum of requests.
So the cluster's cost is set by what pods *ask for*. Over-asking wastes nodes; under-asking packs
too many pods onto a node, which then throttles CPU or evicts and OOM-kills pods.

| | CPU | Memory |
|---|---|---|
| Request | guaranteed share; scheduling | scheduling; eviction order under pressure |
| Limit | hard cap → **throttling** (latency) | hard cap → **OOM kill** (restart) |
| Compressible? | yes: slower, not dead | no: over the limit = killed |

Lab policy (week 6 and now): CPU requests, no CPU limits; memory request and a memory limit.

## The recipe in finops/rightsize.py

```
CPU request    = p95( per-pod CPU usage over 7 days ) x 1.2, rounded up to 5m, at least 10m
memory request = max( per-pod working set over 7 days ) x 1.3, rounded up to 16Mi, at least 32Mi
memory limit   = 2 x memory request
```

- **7 days** covers the weekly cycle. Less than 24 h of data: no recommendation.
- **p95 for CPU**: CPU is compressible, a short burst above the request borrows from neighbours.
- **max for memory**: memory is not compressible, one spike over the limit is a kill.
- **Headroom** (1.2 / 1.3) for growth and for the next release being a bit heavier.
- **Skip changes under 10%**: every change rolls the Deployment; don't churn for pennies.

PromQL used (per container, max over pods):

```promql
max by (container) (quantile_over_time(0.95,
  rate(container_cpu_usage_seconds_total{namespace="shop"}[5m])[7d:5m]))
max by (container) (max_over_time(container_memory_working_set_bytes{namespace="shop"}[7d]))
```

## Reading the sample result

| | CPU | Memory | Why |
|---|---|---|---|
| catalog | 50m → 15m | 96Mi (keep) | p95 is 11m: three quarters of its CPU request was never used |
| frontend | 50m → 35m | 96Mi → 112Mi | memory max 84Mi is too close to 96Mi with headroom |
| orders | 50m → **110m** | 128Mi → **160Mi** | p95 90m: it was bursting past its request every peak, borrowing CPU and at risk under contention |

Net effect on reserved cost: roughly zero. The value is that the requests are now *true*, which is
what lets Karpenter bin-pack the shop onto one small node safely.

## Side effects to check

- **HPA** targets are a percentage of the request. catalog at 15m with a 70% target scales out at
  10.5m of CPU, three times sooner than before. Re-tune targets (or scale on RPS/latency) when requests change.
- **Quality of Service**: requests = limits for both CPU and memory = Guaranteed (evicted last). Our
  pods are Burstable. Fine for stateless pods.
- **JVM / Go / Python memory**: runtimes size heaps from the limit (JVM `MaxRAMPercentage`, Go `GOMEMLIMIT`).
  Changing the limit changes GC behaviour.
- **Startup**: some apps need much more CPU at startup than at steady state. A low request makes
  startup slow and readiness probes fail.

## Tools

- **VPA** (Vertical Pod Autoscaler) in `updateMode: "Off"` gives recommendations per container
  without restarting anything. Don't run VPA in Auto mode and HPA on CPU for the same Deployment.
- **Goldilocks** wraps VPA recommendations in a dashboard.
- **Kubecost/OpenCost** right-sizing views; **AWS Compute Optimizer** for EC2 and (with
  enhanced metrics) node groups.
- Our script: transparent maths, unit-tested, sample data, runs anywhere.

## Process at work

1. Recommend weekly, review per team, apply through Git (values files), never by hand.
2. Change one service at a time; watch its SLO dashboard for a day.
3. Track "requested vs used" per team as a KPI (week 9 idle cost panel).
