# Tutorial: Kubernetes objects and kubectl for support engineers

## 1. Architecture in one picture

```
            kubectl / CI / Argo CD
                    │  HTTPS (REST)
             ┌──────▼──────┐
             │ API server  │◄──── controllers (Deployment, ReplicaSet, Node, Job …)
             └──────┬──────┘◄──── scheduler (picks a node for each new pod)
                    │ watches
               ┌────▼────┐
               │  etcd   │  (the cluster's database: desired + current state)
               └─────────┘
  every node:  kubelet (starts containers via containerd) · kube-proxy · CNI
```

Everything is a **reconcile loop**: you declare desired state, controllers keep moving actual state towards it. When something "won't fix itself", find which controller is responsible and read its events.

## 2. Core objects

| Object | What it does | Typical use |
|---|---|---|
| Pod | 1+ containers sharing network and volumes | smallest unit that runs |
| Deployment → ReplicaSet → Pods | keeps N identical pods; rolling updates; rollback | stateless web services |
| StatefulSet | stable names (`db-0`), stable storage per pod | databases, Kafka |
| DaemonSet | one pod per node | log/metrics agents, CNI |
| Job / CronJob | run to completion / on a schedule | migrations, reports |
| Service | stable virtual IP + DNS for a set of pods (label selector) | `catalog.shop.svc.cluster.local` |
| Ingress / Gateway API | HTTP routing from outside | `/api` → api service |
| ConfigMap / Secret | config / sensitive config (Secrets are base64, not encrypted unless KMS envelope encryption is on) | URLs, flags, passwords |
| Namespace | grouping, RBAC and quota boundary | one per app or team |
| ServiceAccount | identity for pods | RBAC, Pod Identity |
| HPA | scales replicas on metrics | week 6 |
| PodDisruptionBudget | limits voluntary disruptions | week 6 |

### Service types

| Type | Reachable from | On EKS |
|---|---|---|
| ClusterIP (default) | inside the cluster | |
| NodePort | `<any node IP>:30000-32767` | rarely used directly |
| LoadBalancer | outside | NLB via AWS Load Balancer Controller |
| Headless (`clusterIP: None`) | DNS returns pod IPs | StatefulSets |

`kubectl get endpoints <svc>` (or `endpointslices`) shows which pod IPs a Service currently sends to. **Empty endpoints = no Ready pod matches the selector.** That is the most common "service is down" cause.

## 3. Probes

| Probe | Question | On failure |
|---|---|---|
| startupProbe | "Has it finished starting?" | liveness/readiness wait; after `failureThreshold` the container restarts |
| livenessProbe | "Is it stuck?" | **container restarted** |
| readinessProbe | "Can it take traffic now?" | **removed from Service endpoints**, not restarted |

Rules of thumb:
- Liveness should check only the process itself. If liveness checks the database and the DB blips, every pod restarts at once: a self-inflicted outage.
- Readiness may check critical dependencies.
- Give slow starters a startupProbe instead of a huge `initialDelaySeconds`.

## 4. Requests, limits and QoS

```yaml
resources:
  requests: { cpu: 100m, memory: 128Mi }   # scheduler reserves this
  limits:   { memory: 256Mi }               # hard ceiling
```

- **CPU** is compressible: over the limit → **throttled** (slow, no restart). Many teams set no CPU limit to avoid throttling, but always set requests.
- **Memory** is not: over the limit → **OOMKilled**, exit code 137.
- **QoS classes:** Guaranteed (requests = limits for all), Burstable (some requests), BestEffort (none, evicted first under node pressure).
- `100m` = 0.1 vCPU. `128Mi` = 128 × 2^20 bytes.

## 5. Rolling updates

```yaml
strategy:
  type: RollingUpdate
  rollingUpdate: { maxUnavailable: 0, maxSurge: 1 }
```

Kubernetes creates a new ReplicaSet, adds one new pod, waits until it is **Ready**, removes one old pod, repeats. Without a readiness probe, "Ready" just means "started", so a broken version can roll out completely. `kubectl rollout undo` switches back to the previous ReplicaSet.

## 6. The debugging toolkit

```bash
# Where is it and what state is it in?
kubectl get pods -n <ns> -o wide
kubectl get pods -A --field-selector=status.phase!=Running

# Why? (events at the bottom: scheduling, image pull, probes, OOM)
kubectl describe pod <pod> -n <ns>
kubectl get events -n <ns> --sort-by=.lastTimestamp

# What did the app say? (--previous = the crashed container)
kubectl logs <pod> -n <ns> -c <container> --previous
kubectl logs -n <ns> -l app=hello --tail=50 --prefix

# Get inside
kubectl exec -it <pod> -n <ns> -- sh
kubectl debug -it <pod> -n <ns> --image=busybox:1.37 --target=<container>   # ephemeral debug container for distroless images
kubectl run tmp --rm -it --image=nicolaka/netshoot -- bash                 # network toolbox pod

# Traffic
kubectl get svc,endpoints -n <ns>
kubectl port-forward -n <ns> svc/hello 8080:80

# Resources
kubectl top pods -n <ns> --containers
kubectl describe node <node>          # Allocated resources, Conditions (MemoryPressure, DiskPressure)

# Rollouts
kubectl rollout status deploy/<d> -n <ns>
kubectl rollout history deploy/<d> -n <ns>
kubectl rollout undo deploy/<d> -n <ns> [--to-revision=N]
kubectl rollout restart deploy/<d> -n <ns>

# Output tricks
kubectl get pod <pod> -o yaml
kubectl get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.containerStatuses[0].restartCount}{"\n"}{end}'
kubectl explain deployment.spec.strategy
```

## 7. Pod states cheat sheet

| Status | Usual cause | First check |
|---|---|---|
| Pending | no node fits (CPU/memory/taints/affinity), PVC not bound | `describe pod` → Events |
| ContainerCreating (long) | image pulling, volume mount, CNI out of IPs | `describe pod` |
| ImagePullBackOff / ErrImagePull | wrong name/tag, private registry auth, rate limit | image string, ECR permissions |
| CrashLoopBackOff | process exits: bad config, missing env, failing dependency | `logs --previous` |
| OOMKilled (exit 137) | memory limit too low or a leak | `describe pod` Last State, memory graph |
| Running, not Ready | readiness probe failing | probe path/port, `describe` events |
| Terminating (stuck) | finalizers, node unreachable | `get pod -o yaml` finalizers, node status |
| Evicted | node under memory/disk pressure | `describe node` |

Exit codes: 0 normal, 1 app error, 137 SIGKILL (OOM or kill after grace period), 143 SIGTERM, 139 segfault.

## 8. k9s (optional)

`k9s -n hello`: `:pods`, `l` logs, `d` describe, `s` shell, `ctrl-k` kill, `:events`, `/` filter. Fast for on-call, but know the raw kubectl commands for interviews.
