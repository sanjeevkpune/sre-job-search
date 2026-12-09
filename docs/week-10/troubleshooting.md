# Week 10 troubleshooting scenarios

### 1. Pods stay Pending and Karpenter launches nothing
- `kubectl -n kube-system logs deploy/karpenter | grep -i -E 'error|incompatible|could not'`.
- "incompatible with nodepool": the pod requires something the NodePool doesn't allow (arch, zone, an
  instance size bigger than 4 vCPU, a toleration for a taint).
- NodePool `limits` reached: `kubectl get nodepool shop -o yaml` → status resources vs limits.
- EC2NodeClass not ready: `kubectl get ec2nodeclass default -o yaml` → conditions. Usually subnets or
  security groups not found by the `karpenter.sh/discovery` tag, or the node role name doesn't match.

### 2. Karpenter launches instances but they never join
- Node role missing the EKS access entry (the Terraform module creates it; was `enable_karpenter` applied?).
- Security group doesn't allow the control plane ↔ node traffic: the tagged SG must be the EKS *node* SG.
- Instance in a subnet without a route to the internet or VPC endpoints (can't pull images, can't reach EKS).

### 3. Karpenter controller CrashLoopBackOff
- Wrong `settings.clusterName` or the controller can't get credentials: check the Pod Identity
  association (`aws eks list-pod-identity-associations --cluster-name sre-lab`) for namespace
  `kube-system`, ServiceAccount `karpenter`.
- `interruptionQueue` name wrong: compare with `terraform output karpenter_queue_name`.
- Version incompatible with the Kubernetes version: Kubernetes 1.36 needs Karpenter ≥ 1.13.

### 4. Nodes keep churning (consolidation loop)
- Pods constantly moved: raise `consolidateAfter`, set a disruption budget schedule, check for
  deployments that scale up and down every few minutes (HPA flapping).
- A pod requiring a specific node shape after every reschedule; spread constraints fighting consolidation.

### 5. Consolidation never removes an under-used node
- A PDB that allows zero disruptions (minAvailable equal to replicas, or a single-replica Deployment with minAvailable 1).
- Pods with `karpenter.sh/do-not-disrupt: "true"`, pods without a controller, or local storage (emptyDir with data, hostPath).
- The node is from the managed node group, not Karpenter: Karpenter only consolidates its own nodes.

### 6. After right-sizing, the HPA scales out constantly
- HPA utilisation is relative to the request. catalog went from 50m to 15m: 10.5m of usage is now
  70%. Raise `targetCPU`, raise `minReplicas` only if needed, or scale on RPS/latency instead.

### 7. Pods OOMKilled after right-sizing
- Memory max came from a quiet week; a batch job, cache warm-up or traffic peak needs more. Use a
  longer window, larger headroom, and look at `container_memory_working_set_bytes` around the kill.
- Runtime sized from the limit (JVM, `GOMEMLIMIT`): it now uses less heap and collects more often, or
  the opposite.

### 8. Latency went up after right-sizing CPU
- CPU throttling: `rate(container_cpu_cfs_throttled_periods_total[5m]) / rate(container_cpu_cfs_periods_total[5m])`.
  We set no CPU limits in the lab, so throttling means a limit came from somewhere else (LimitRange in the namespace).
- Noisy neighbours on a tighter-packed node: CPU request is the guaranteed share; raise it for latency-sensitive services.

### 9. `exec format error` / CrashLoopBackOff only on arm64 nodes
- The image has no arm64 variant: `docker buildx imagetools inspect <image>` should list both
  `linux/amd64` and `linux/arm64`. CI only builds multi-arch when pushing to ECR; local/kind images are amd64.
- Third-party images (old exporters, sidecars) without arm64: pin those pods to amd64 with a nodeSelector.

### 10. Spot interruption caused errors
- Was the interruption queue configured? Without it the node vanishes with no drain. Check Karpenter
  logs for "interruption" events.
- PDB, replicas and spread: were both replicas on the same Spot node? (ScheduleAnyway spread is soft.)
- Graceful shutdown too slow: requests in flight longer than the grace period, readiness not failing first.

### 11. Spot capacity unavailable, everything on on-demand
- NodePool too narrow (few instance types or one AZ). Widen categories, sizes and generations.
- Expected sometimes: the report's sensitivity table covers it. Watch `make nodes` and the bill.

### 12. `make down` hangs or fails deleting the VPC
- Instances launched by Karpenter are not in Terraform state. `make down` now removes NodePools first;
  if the cluster is already gone, `make cost` lists leftover Karpenter instances: terminate them in the
  EC2 console (filter tag `karpenter.sh/nodepool`), then run `make down` again.
- Load balancers from Services/Ingress still exist (week 2 scenario): the shop namespace must go first.

### 13. Karpenter nodes appear as untagged in Cost Explorer
- Terraform `default_tags` don't reach them. Tags must be in the EC2NodeClass `spec.tags` (they are in
  ours). Existing nodes keep old tags until replaced: `expireAfter` or a drift-triggered replacement.

### 14. The bill didn't drop as much as the report said
- The report is a model on published prices. Compare by usage type in Cost Explorer: Spot price that
  day, hours the cluster actually ran, NAT bytes, a second node Karpenter kept for spread or limits.
- Savings show the next day at the earliest; compare full weeks, not a partial day.
- A Savings Plan or credits mask changes: use unblended cost without credits for engineering comparisons.

### 15. Graviton managed node group fails to create
- `node_ami_type` and `node_instance_types` must match: `AL2023_ARM_64_STANDARD` with t4g/m7g/c7g,
  `AL2023_x86_64_STANDARD` with t3/m6i. Mixing them fails at apply.
