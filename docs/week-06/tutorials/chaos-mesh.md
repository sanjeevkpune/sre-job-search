# Chaos Mesh

A CNCF project for chaos experiments on Kubernetes, driven by custom resources. Alternatives:
LitmusChaos (CNCF, experiment hub), Gremlin and Steadybit (commercial, SaaS), AWS FIS (has EKS pod actions too).

## 1. Architecture

```
chaos-controller-manager  watches PodChaos/NetworkChaos/... objects, schedules them
chaos-daemon (DaemonSet)  privileged agent on every node; enters the target pod's namespaces
                          (tc for network faults, stress-ng for CPU/memory, kills processes)
chaos-dashboard           web UI to create/observe experiments (optional)
```

The daemon is privileged and has host access: install it only on clusters you are allowed to
break, and restrict namespaces.

## 2. Install (lab)

```bash
make chaos-mesh
# = helm upgrade --install chaos-mesh chaos-mesh/chaos-mesh -n chaos-mesh --create-namespace -f chaos/chaos-mesh/values.yaml
#   kubectl annotate ns shop chaos-mesh.org/inject=enabled
kubectl -n chaos-mesh get pods
```

`chaos/chaos-mesh/values.yaml` sets the containerd socket (EKS AL2023 and kind both use containerd)
and `enableFilterNamespace: true`: only namespaces with the annotation can be targeted.

## 3. Experiment types used here

| File | Kind | Effect |
|---|---|---|
| `pod-kill-catalog.yaml` | `Schedule` of `PodChaos` `pod-kill` | kill one catalog pod every 30 s |
| `network-delay-catalog.yaml` | `NetworkChaos` `delay` | +300 ms ±50 ms on catalog for 60 s |
| `stress-orders.yaml` | `StressChaos` | 2 CPU workers at 90% in one orders pod for 120 s |

Others worth knowing: `pod-failure` (pod unavailable without being killed), `container-kill`,
`NetworkChaos` `loss`/`partition`/`bandwidth`, `IOChaos` (disk latency/errors), `TimeChaos`
(clock skew: great for certificate and token bugs), `DNSChaos`, `HTTPChaos` (abort/delay specific
HTTP requests), `Workflow` (sequences and parallel steps).

Key fields: `mode` (`one`, `all`, `fixed: N`, `fixed-percent`, `random-max-percent`),
`selector` (namespaces, labels, pod names), `duration`.

## 4. Running

```bash
kubectl apply -f chaos/chaos-mesh/network-delay-catalog.yaml
kubectl -n shop get networkchaos
kubectl -n shop describe networkchaos network-delay-catalog     # Events: injected into which pods
# stop early: delete the object (Chaos Mesh restores the pods)
```

With probes and a report: `kubectl -n shop port-forward svc/frontend 8080:80`, then
`make chaos EXP=k8s-network-delay` (the experiment file applies and removes the object).

## 5. Troubleshooting

| Symptom | Check |
|---|---|
| Object created, nothing happens | namespace annotation missing (`enableFilterNamespace`); `describe` → events |
| `failed to get container runtime` | wrong `chaosDaemon.runtime`/`socketPath` for the node OS |
| Network delay has no effect | target pod has no `tc` capability? chaos-daemon logs; mode/selector matched 0 pods |
| Experiment stuck after deletion | finalizers: the daemon couldn't recover the pod; restart the pod |
| Pod kill but no restarts seen | Deployment replaced the pod (new name): watch `get pods -w` not `restarts` |
