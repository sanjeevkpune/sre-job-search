# Tutorial: Amazon EKS

## 1. Who manages what

```
┌──────────── AWS-managed (you pay USD 0.10/h) ────────────┐
│ API server · etcd · scheduler · controller-manager        │
│ runs in an AWS account, across 3 AZs, patched by AWS      │
└───────────────────────────┬───────────────────────────────┘
                            │ ENIs in your private subnets
┌───────────── you manage (EC2 bill) ───────────────────────┐
│ worker nodes: kubelet, containerd, VPC CNI, kube-proxy    │
│ add-on versions · node AMIs · upgrades · your workloads   │
└───────────────────────────────────────────────────────────┘
```

Shared responsibility: AWS keeps the control plane available and patched. You keep nodes patched, add-ons current, workloads healthy and the cluster on a supported version.

## 2. Compute options

| Option | You manage | Good for |
|---|---|---|
| **Managed node groups** (this lab) | instance type, scaling numbers; AWS handles the ASG, draining on upgrade | most teams |
| Self-managed nodes | everything (AMI, ASG, bootstrap) | custom AMIs, special OS |
| **Fargate** | nothing (one micro-VM per pod) | spiky/batch, strict isolation; no DaemonSets, no GPUs |
| **Karpenter** | NodePool rules | fast, right-sized, Spot-friendly scaling (week 10) |
| **EKS Auto Mode** | almost nothing (AWS runs Karpenter, CNI, LB controller) | teams that want less to operate |

## 3. Add-ons

| Add-on | Job | If it breaks |
|---|---|---|
| `vpc-cni` (`aws-node` DaemonSet) | gives pods VPC IPs | pods stuck `ContainerCreating`, "failed to assign an IP address" |
| `coredns` | cluster DNS | every service-to-service call fails with DNS errors |
| `kube-proxy` | Service virtual IPs (iptables/IPVS rules) | ClusterIP services unreachable |
| `eks-pod-identity-agent` | serves AWS creds to pods with Pod Identity | AWS SDK calls get AccessDenied / no credentials |
| `metrics-server` | CPU/memory for `kubectl top` and HPA | HPA shows `<unknown>` |
| `aws-ebs-csi-driver` | PersistentVolumes on EBS | PVCs stuck `Pending` |

`before_compute = true` in `eks.tf` installs vpc-cni before the node group, so the first nodes come up with working pod networking.

## 4. Access: who can run kubectl

Authentication is IAM: `aws eks get-token` produces a signed token; the API server checks it with AWS.
Authorisation is Kubernetes RBAC. The mapping between them:

- **Access entries** (current): an EKS API object linking an IAM principal to an access policy (`AmazonEKSClusterAdminPolicy`, `AmazonEKSViewPolicy` …) or to Kubernetes groups.
  ```bash
  aws eks create-access-entry --cluster-name sre-lab --principal-arn arn:aws:iam::123:role/dev-team
  aws eks associate-access-policy --cluster-name sre-lab --principal-arn arn:aws:iam::123:role/dev-team \
    --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSViewPolicy \
    --access-scope type=namespace,namespaces=shop
  ```
- **`aws-auth` ConfigMap** (legacy): a YAML map in `kube-system`. One typo could lock everyone out. Know it exists.

`enable_cluster_creator_admin_permissions = true` creates an access entry for whoever ran Terraform. If a teammate runs `kubectl` and gets `You must be logged in to the server (Unauthorized)`, they need an access entry.

## 5. Pods calling AWS without keys

| | IRSA | EKS Pod Identity |
|---|---|---|
| Setup per cluster | OIDC provider | install `eks-pod-identity-agent` add-on |
| Link | annotate ServiceAccount `eks.amazonaws.com/role-arn` | `aws eks create-pod-identity-association` |
| Role trust policy | trusts the cluster's OIDC provider + SA name (cluster-specific) | trusts `pods.eks.amazonaws.com` (reusable across clusters) |
| Use | older clusters, some add-ons | new work (this repo from week 2) |

Never put access keys in a Kubernetes Secret.

## 6. Upgrades

Kubernetes ships about 3 minor versions per year. EKS gives each version 14 months of standard support, then 12 months of **extended support** at a much higher hourly price, then auto-upgrades the control plane.

Order:
1. Read the release notes; check for removed APIs (`kubent`, `pluto`, or EKS **Upgrade insights** in the console).
2. Upgrade the **control plane**, one minor at a time (1.35 → 1.36, never skip).
3. Upgrade **add-ons** to versions compatible with the new release (`aws eks describe-addon-versions`).
4. Upgrade **nodes** (managed node group: rolling replace, respects PodDisruptionBudgets).
5. Upgrade cluster tools (Helm charts, Karpenter, LB controller).

Rollback: in-place upgrades can be rolled back to the previous minor version within 7 days on recent EKS, but plan as if you can't. Blue/green clusters are the safer pattern for big jumps.

In Terraform: change `kubernetes_version`, `terraform plan`, apply. The module upgrades the control plane, then node groups.

## 7. Observability built in

- Control-plane logs (`api`, `audit`, `authenticator`, `controllerManager`, `scheduler`) to CloudWatch Logs `/aws/eks/<cluster>/cluster`.
- Audit logs answer "who deleted this deployment?":
  ```
  fields @timestamp, user.username, verb, objectRef.namespace, objectRef.name
  | filter verb = "delete" and objectRef.resource = "deployments"
  | sort @timestamp desc
  ```
- Console → Observability dashboard; **Cluster insights** flags upgrade blockers and health issues.

## 8. Useful commands

```bash
aws eks update-kubeconfig --name sre-lab --region ap-south-1
aws eks describe-cluster --name sre-lab
aws eks list-nodegroups --cluster-name sre-lab
aws eks describe-nodegroup --cluster-name sre-lab --nodegroup-name <ng> --query 'nodegroup.health'
aws eks list-addons --cluster-name sre-lab
aws eks describe-addon-versions --addon-name vpc-cni --kubernetes-version 1.36 --query 'addons[].addonVersions[0].addonVersion'
aws eks list-access-entries --cluster-name sre-lab
aws eks describe-cluster-versions --query 'clusterVersions[].[clusterVersion,status,endOfStandardSupportDate]' --output table
kubectl get nodes -L eks.amazonaws.com/nodegroup,node.kubernetes.io/instance-type,topology.kubernetes.io/zone
kubectl -n kube-system get ds aws-node -o jsonpath='{.spec.template.spec.containers[0].image}'
```

## 9. Common mistakes

- Nodes in public subnets.
- Subnets too small for VPC CNI → `InsufficientFreeAddressesInSubnet`.
- Forgetting the cluster runs overnight (USD 0.10/h control plane + nodes + NAT).
- Skipping minor versions or ignoring the extended-support date: the bill jumps 6× for the control plane.
- Deleting the node group before draining → pods with no PDB go down at once.
