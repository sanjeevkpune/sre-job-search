# Kubernetes availability: replicas, probes, PDB, HPA, topology spread

Chart: `deploy/helm/sre-shop/templates/services.yaml`, `templates/resilience.yaml`, values under `resilience:`.

## 1. Layers of protection

```
lose a process  → container restart (liveness probe, restartPolicy)
lose a pod      → other replicas + readiness removes it from the Service
lose a node     → replicas on other nodes (topology spread) + node group replaces the node
lose an AZ      → replicas in other AZs (zone spread) + subnets in 2+ AZs (week 1 VPC)
voluntary drain → PodDisruptionBudget keeps a minimum running
load spike      → HPA adds pods, Cluster Autoscaler/Karpenter adds nodes
bad deploy      → maxUnavailable 0 rolling update + readiness + rollback (week 2)
```

## 2. Replicas and probes (recap from week 2)

- At least **2 replicas** for anything users touch. One replica = every restart is an outage.
- **readinessProbe** (`/readyz`, checks dependencies like the DB): failing → pod removed from Service endpoints, not restarted.
- **livenessProbe** (`/healthz`, process only): failing → container restarted. Never check dependencies here, or a DB blip restarts every pod (a self-inflicted outage).
- **startupProbe**: gives slow starters time before liveness begins.
- `preStop: sleep 5`: the endpoint removal and the SIGTERM race; the sleep lets load balancers stop sending traffic first.

## 3. PodDisruptionBudget

```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
spec:
  minAvailable: 1          # or maxUnavailable: 1, or a percentage
  selector: { matchLabels: { app: catalog } }
```

Protects against **voluntary** disruptions that go through the Eviction API: `kubectl drain`, node
upgrades, Cluster Autoscaler / Karpenter consolidation. It does **not** protect against node
crashes, OOM kills or `kubectl delete pod`.

Traps:
- `minAvailable` equal to replicas (1 replica, minAvailable 1) → drains hang forever. That is why
  `values-kind.yaml` (1 replica) disables PDBs.
- EKS managed node group upgrades respect PDBs for up to 15 minutes, then force.
- A PDB with a selector matching nothing is silently useless: check `kubectl get pdb` shows `ALLOWED DISRUPTIONS`.

## 4. HorizontalPodAutoscaler

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
spec:
  minReplicas: 2
  maxReplicas: 6
  metrics: [{ type: Resource, resource: { name: cpu, target: { type: Utilization, averageUtilization: 70 } } }]
  behavior:
    scaleUp:   { stabilizationWindowSeconds: 0,   policies: [{ type: Percent, value: 100, periodSeconds: 30 }] }
    scaleDown: { stabilizationWindowSeconds: 300, policies: [{ type: Pods,    value: 1,   periodSeconds: 60 }] }
```

- Needs **metrics-server** (EKS add-on `metrics-server`, or `helm install metrics-server`).
- Utilization is relative to the **request**: no CPU request = HPA cannot compute (`<unknown>`).
- Formula: `desired = ceil(current × currentMetric / target)`.
- Scale up fast, scale down slowly (flapping costs more than a few idle pods).
- When HPA is on, **don't set `replicas` in the Deployment**: every `helm upgrade` / Argo sync would
  reset it and fight the HPA. The chart omits `replicas` when `resilience.autoscaling.enabled`.
- Custom metrics (requests per second, queue length) via Prometheus Adapter or **KEDA**: often
  better than CPU for I/O-bound Python services.
- HPA adds pods in seconds; new **nodes** take 1–3 minutes (Cluster Autoscaler) or less with Karpenter.

Try it: `kubectl apply -f chaos/chaos-mesh/stress-orders.yaml` and `kubectl -n shop get hpa -w`.

## 5. topologySpreadConstraints

```yaml
topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: topology.kubernetes.io/zone
    whenUnsatisfiable: ScheduleAnyway
    labelSelector: { matchLabels: { app: catalog } }
  - maxSkew: 1
    topologyKey: kubernetes.io/hostname
    whenUnsatisfiable: ScheduleAnyway
    labelSelector: { matchLabels: { app: catalog } }
```

Without it, the scheduler may put both replicas on the same node: one node failure = outage, and
the FIS node-termination experiment would show it. `ScheduleAnyway` = preference (pods still
schedule if only one zone has room); `DoNotSchedule` = hard rule (pods stay Pending instead).
Older alternative: `podAntiAffinity`.

## 6. Other availability tools

| Tool | Use |
|---|---|
| `PriorityClass` | important pods evict less important ones under pressure |
| Resource requests/limits | scheduling and protection from noisy neighbours (week 10 for right-sizing) |
| Multiple node groups / Karpenter NodePools | isolate system add-ons from workloads |
| `maxUnavailable: 0, maxSurge: 1` | rolling updates never reduce capacity |
| Argo Rollouts canary | stop a bad version at 10% of traffic |

## 7. Checks

```bash
kubectl -n shop get pdb                       # ALLOWED DISRUPTIONS must be ≥ 1
kubectl -n shop get hpa                       # TARGETS must not be <unknown>
kubectl -n shop get pods -o wide              # NODE column: replicas on different nodes?
kubectl get nodes -L topology.kubernetes.io/zone
kubectl drain <node> --ignore-daemonsets --delete-emptydir-data --dry-run=server
```
