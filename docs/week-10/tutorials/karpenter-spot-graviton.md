# Karpenter, Spot and Graviton

## Karpenter in one paragraph

Cluster Autoscaler scales **node groups**: you choose instance types up front, it changes the
count. Karpenter has no node groups: it watches **pending pods**, computes what they need (CPU,
memory, arch, zone, capacity type, taints), asks EC2 for the cheapest instance that fits from a
wide list, and launches it directly (EC2 Fleet). Later it **consolidates**: if pods on a node could
run elsewhere, or on a cheaper node, it drains and replaces or removes it. Result: fewer, better-
packed nodes, Spot by default where allowed, and no node-group sprawl.

## The objects

```
NodePool (karpenter.sh/v1)        what is allowed: capacity types, arch, instance families/sizes,
                                  zones, taints/labels, limits, disruption (consolidation, expiry, budgets)
EC2NodeClass (karpenter.k8s.aws/v1)  how to launch: AMI (alias al2023@...), IAM role, subnets and
                                  security groups by tag, block devices, instance tags, user data
NodeClaim                          one per launched node (Karpenter creates these; `kubectl get nodeclaims`)
```

Our `k8s/karpenter/nodepool.yaml`:

- `capacity-type In [spot, on-demand]`: Karpenter prefers Spot when both are allowed and falls back
  to on-demand when Spot is unavailable.
- `arch In [arm64, amd64]`, categories t/c/m, 2-4 vCPU, generation > 2: dozens of instance types,
  so Spot pools are deep and interruptions are rare.
- `consolidationPolicy: WhenEmptyOrUnderutilized`, `consolidateAfter: 2m`, budget `nodes: "1"`.
- `expireAfter: 720h`: nodes are replaced monthly, picking up patched AMIs.
- `limits: cpu 8, memory 32Gi`: a runaway replica count can't buy unlimited nodes.
- `tags` on the EC2NodeClass: **Terraform default_tags don't apply to instances Karpenter launches**.
  Without these, every Karpenter node shows up untagged in the bill.

## The AWS side (infra/envs/lab/karpenter.tf)

`terraform-aws-modules/eks/aws//modules/karpenter` creates:

- the **controller IAM role**, bound to the `karpenter` ServiceAccount with **EKS Pod Identity**
  (no IRSA annotations needed);
- the **node IAM role** and an **EKS access entry** so nodes can join the cluster;
- an **SQS queue** with **EventBridge rules** for Spot interruption warnings, rebalance
  recommendations, scheduled maintenance and instance state changes. Karpenter reads the queue
  and drains the node *before* the two-minute notice runs out. Without the queue, the pod just dies.

Discovery: the private subnets and the node security group carry `karpenter.sh/discovery=<cluster>`.
Only one security group should carry the tag.

The controller itself runs on the small managed node group (label `karpenter.sh/controller=true`):
Karpenter must not run on nodes it manages, or it could consolidate itself away.

## Spot safely

Spot is safe for a workload when:

1. **Replicas ≥ 2 and a PDB** (week 6: `minAvailable: 1`): a drain never takes all pods.
2. **Spread** across zones and nodes (week 6 topology spread) so one reclaimed node is a fraction.
3. **Graceful shutdown** within the 2-minute window: `terminationGracePeriodSeconds: 30`, readiness
   fails first, in-flight requests finish.
4. **Interruption handling**: the SQS queue above.
5. **No local state**: postgres stays on on-demand (it has no `preferSpot` affinity and its EBS volume
   is pinned to one AZ). Production: RDS.
6. **Diversification**: many instance types. A NodePool with only `t3.medium` gets interrupted together.

`scheduling.preferSpot=true` in the chart adds a *preferred* node affinity for
`karpenter.sh/capacity-type=spot`. Preferred, not required: if Spot runs out, pods still schedule.

Test it: drain the Spot node while `make load` runs, or use AWS FIS
`aws:ec2:send-spot-instance-interruptions` (week 6 has FIS set up) for a real interruption notice.

## Graviton

- Images: CI builds `linux/amd64,linux/arm64` with buildx + QEMU when pushing to ECR. One tag, a
  manifest list; each node pulls its own architecture.
- Nodes: managed node group `node_ami_type = "AL2023_ARM_64_STANDARD"`, `node_instance_types = ["t4g.large"]`.
  Karpenter: `kubernetes.io/arch In [arm64, amd64]` lets it pick whichever is cheaper.
- Pin a workload to arm64 with `scheduling.nodeSelector: { kubernetes.io/arch: arm64 }`; to keep one
  off it (an amd64-only image), `kubernetes.io/arch: amd64`.
- Symptom of a missing arm64 image: `exec format error` in the container log, CrashLoopBackOff only on arm nodes.

## Observing Karpenter

```bash
make nodes                                            # capacity type, instance type, arch, zone
kubectl get nodepools,nodeclaims
kubectl -n kube-system logs deploy/karpenter -f | grep -E 'launched|disrupting|consolidat|interrupt'
kubectl get events -A --field-selector source=karpenter
```

Karpenter also exposes Prometheus metrics (node counts, pod scheduling latency, disruption
decisions, interruption messages). Scrape them with a ServiceMonitor to graph consolidation savings.

## Cluster Autoscaler vs Karpenter (interview table)

| | Cluster Autoscaler | Karpenter |
|---|---|---|
| Unit | node group (ASG) | individual instance |
| Instance choice | fixed per group | per pending pod set, from a wide list |
| Speed | ASG round trip | direct EC2 Fleet calls, usually faster |
| Consolidation | scale-down of empty/underused nodes | also replaces with cheaper nodes |
| Spot | one group per type mix | native, price-capacity-optimized |
| Portability | many clouds | AWS (and Azure provider) |
