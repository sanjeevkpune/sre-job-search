# Week 10 command reference: cost optimisation (right-sizing, Karpenter, Spot, Graviton)

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile`, `scripts/cost-guard.sh`, the `finops/` scripts, `finops/README.md` and the CI workflows.
Earlier weeks: [1](../week-01/commands.md) · [2](../week-02/commands.md) · [3](../week-03/commands.md) ·
[4](../week-04/commands.md) · [5](../week-05/commands.md) · [6](../week-06/commands.md) ·
[7](../week-07/commands.md) · [8](../week-08/commands.md) · [9](../week-09/commands.md).

- ⚠️ marks commands that change capacity or delete nodes.

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make rightsize` | Recommends CPU and memory requests from 7 days of usage: CPU p95 × 1.2, memory max × 1.3. `PROM=` sets the URL; `SAMPLE=1` uses saved data. | `python3 finops/rightsize.py --prometheus <PROM>` (or `--sample finops/samples/usage-7d.json`) |
| `make estimate` | Monthly AWS estimate for a scenario file, using `finops/prices.yaml`. | `python3 finops/estimate.py <SCENARIO>` (default `finops/scenarios/before.yaml`) |
| `make savings-report` | Writes the before/after report. | `python3 finops/savings_report.py --out finops/reports/before-after.md` |
| `make karpenter` | Installs Karpenter and the shop NodePool (needs `enable_karpenter=true` applied in Terraform). | `helm upgrade --install karpenter oci://public.ecr.aws/karpenter/karpenter --version 1.15.1 -n kube-system --set settings.clusterName=sre-lab --set settings.interruptionQueue=<queue> --set nodeSelector."karpenter\.sh/controller"=true ... --wait`, then `CLUSTER_NAME=sre-lab envsubst < k8s/karpenter/nodepool.yaml \| kubectl apply -f -` |
| `make nodes` | Lists nodes with capacity type (Spot or on-demand), instance type, CPU architecture and zone. | `kubectl get nodes -L karpenter.sh/capacity-type,eks.amazonaws.com/capacityType,node.kubernetes.io/instance-type,kubernetes.io/arch,topology.kubernetes.io/zone` |
| `make nodes-sleep` ⚠️ | Scales the shop to 0 and the managed node group to 0 overnight. The control plane and NAT still bill; `make down` stops everything. | `kubectl -n shop scale deploy --all --replicas=0`, `sleep 180` (Karpenter removes its empty nodes), `aws eks update-nodegroup-config ... --scaling-config minSize=0,maxSize=4,desiredSize=0` |
| `make nodes-wake` | Scales the node group back to 1. Then Argo CD (or `helm upgrade`) restores the shop. | `aws eks update-nodegroup-config ... --scaling-config minSize=1,maxSize=4,desiredSize=1` |
| `make down` ⚠️ (changed) | Now also deletes Karpenter's NodePools first, so Karpenter terminates the instances Terraform doesn't know about before the VPC is destroyed. | adds `kubectl delete nodepools --all --wait=true` before `terraform destroy` |

Examples: `make estimate SCENARIO=finops/scenarios/after.yaml`, `make rightsize SAMPLE=1`, `make addons karpenter`.

---

## 2. The finops scripts directly

| Command | What it does |
|---|---|
| `python3 finops/rightsize.py --prometheus <url> --window 7d --cpu-headroom 1.2 --mem-headroom 1.3` | Same as `make rightsize`, with the window and headroom factors spelled out so you can change them. |
| `python3 finops/estimate.py finops/scenarios/before.yaml finops/scenarios/after.yaml` | Prices several scenarios side by side. `--prices` picks another price file. |
| `python3 finops/savings_report.py --prices <file> --scenarios <dir> --usage <file> --out <report>` | Builds the report from other inputs, for example your own measured usage. |
| `make cost-report GROUP=service` ⚠️ | After a week on the new setup, compare the model with the real bill (Cost Explorer). |

---

## 3. Karpenter

| Command | What it does |
|---|---|
| `terraform output karpenter_queue_name` | The SQS queue Karpenter reads Spot interruption warnings from. |
| `aws eks list-pod-identity-associations --cluster-name sre-lab` | Karpenter's controller must have a Pod Identity association, or it can't launch instances. |
| `kubectl get nodepools,nodeclaims` | NodePools (rules for what Karpenter may launch) and NodeClaims (each node it launched). |
| `kubectl get nodepool shop -o yaml` | The shop NodePool: allowed instance types, Spot and on-demand, arm64 and amd64, limits, consolidation. Its `status.conditions` explain why it's not ready. |
| `kubectl get ec2nodeclass default -o yaml` | The AMI, subnets, security groups and node role Karpenter uses. Look at `status` for "subnets not found" and similar. |
| `kubectl -n kube-system logs deploy/karpenter -f` | Follows Karpenter's decisions live. |
| `kubectl -n kube-system logs deploy/karpenter \| grep -i -E 'error\|incompatible\|could not'` | Why pods stay Pending: no instance type fits, a taint isn't tolerated, IAM errors. |
| `kubectl -n kube-system logs deploy/karpenter -f \| grep -E 'launched\|disrupting\|consolidat\|interrupt'` | Only the launch, consolidation and Spot-interruption events. |
| `kubectl get events -A --field-selector source=karpenter` | Karpenter's events across namespaces. |
| `kubectl drain <node> --ignore-daemonsets --delete-emptydir-data` ⚠️ | Moves pods off a node to watch Karpenter launch a cheaper one and consolidate. |
| `kubectl delete nodepools --all --wait=true` ⚠️ | Removes every NodePool; Karpenter terminates their nodes. `make down` runs it. |

### Commands in `scripts/cost-guard.sh` (`make cost`, changed)

| Command | Finds |
|---|---|
| `aws ec2 describe-instances --region <region> --filters Name=instance-state-name,Values=running,pending Name=tag-key,Values=karpenter.sh/nodepool --query 'Reservations[].Instances[].[InstanceId,InstanceType,InstanceLifecycle\|\|\`on-demand\`]' --output table` | New: instances Karpenter launched (Terraform doesn't track them), and whether each is Spot or on-demand. |

---

## 4. Multi-architecture images (Graviton)

| Command | What it does |
|---|---|
| `docker buildx build --platform linux/amd64,linux/arm64 ...` | Builds one image for both x86 and ARM (Graviton). CI now does this when it pushes. |
| `docker buildx imagetools inspect <image>` | Lists the platforms in an image. Without `linux/arm64`, pods on Graviton nodes fail with `exec format error`. |

---

## 5. Checks before pushing

| Command | What it does |
|---|---|
| `make finops-test rules-test helm-lint` | finops tests, alert rule tests and the chart (which now has scheduling settings for Spot). |
| `make load` then `make rightsize` | Generates realistic usage, then measures it. |
| `make cost` / `make down` ⚠️ | Check what's still running; destroy at the end of the day. |

## 6. CI

| Command | Where | What it does |
|---|---|---|
| `platforms: linux/amd64,linux/arm64` (when pushing) | `ci.yml` | Builds multi-arch images so the shop can run on Graviton. |
| `python3 finops/rightsize.py --sample ... > /dev/null` and `python3 finops/estimate.py finops/scenarios/before.yaml finops/scenarios/after.yaml` | `validate.yml`, `finops` job | Checks the new scripts run on sample data. |
| `python3 -c "... list(yaml.safe_load_all(open('k8s/karpenter/nodepool.yaml')))"` | `validate.yml` | Checks the Karpenter manifest is valid YAML. |
| `kubeconform -strict -summary -ignore-filename-pattern 'kind-config' -schema-location default -schema-location 'https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json' k8s/` | `validate.yml`, `kubernetes` job | Validates manifests. The second `-schema-location` finds schemas for custom resources (Karpenter's NodePool and EC2NodeClass) in a community catalog. |
