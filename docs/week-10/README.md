# Week 10: Cost optimisation (FinOps "Optimize")

> **Goal for Saturday:** a before/after cost report showing a cut of 30% or more, where every
> dollar saved has a cause, the SLOs still hold, and the risks (Spot running out, a missed
> Kubernetes upgrade) are priced in. Week 9 showed the shop gets 7% of node cost: the rest is
> platform and empty space. This week removes the empty space.

| | |
|---|---|
| **Branch** | `week-10` (built on `week-09`) |
| **New** | `finops/rightsize.py` (requests from p95/max usage), `finops/estimate.py` + `prices.yaml` + `scenarios/` (monthly model), `finops/savings_report.py` → [finops/reports/before-after.md](../../finops/reports/before-after.md); `infra/envs/lab/karpenter.tf` (IAM, Pod Identity, Spot interruption queue); `k8s/karpenter/nodepool.yaml` (Spot + on-demand, arm64 + amd64, consolidation, limits, tags); Make targets `karpenter nodes rightsize estimate savings-report nodes-sleep nodes-wake` |
| **Changed** | right-sized requests in `values.yaml` (orders *up*, catalog and frontend CPU *down*); chart `scheduling:` (preferSpot, nodeSelector, tolerations); multi-arch images (amd64 + arm64) in CI; `node_ami_type` variable for Graviton node groups; Karpenter discovery tags on subnets and the node security group; `make down` removes Karpenter nodes first; `cost-guard.sh` lists Karpenter instances |
| **Deliverable** | [finops/reports/before-after.md](../../finops/reports/before-after.md): $255 → $168 a month always-on (**34% less**), $51 with office hours (**80% less**) |
| **Runs free locally** | right-sizing (sample), estimate, report. Karpenter needs EKS. |

## The levers, biggest first (for this lab)

```
 1. Fewer, cheaper nodes      2 x t3.large on-demand  ->  1 x t4g.large (platform) + 1 small Spot node (shop)
    (Graviton, consolidation)  made possible by right-sized requests and Karpenter bin-packing
 2. Spot for stateless pods   -60..70% on that node; PDBs + spread + interruption queue keep the SLO
 3. Time                      `make down` at night: the control plane and NAT only stop when the cluster does
 4. Small stuff               audit-only control-plane logs, image pulls through the S3 endpoint
 Not a lever here (but is at work): Savings Plans. Commitments only pay off for steady 24x7 usage.
```

---

## Monday: pricing models and where the money goes

**Study:** [tutorials/aws-pricing-models.md](tutorials/aws-pricing-models.md).

1. Re-read your week 9 showback and Cost Explorer report. Write the top 3 cost lines and, for each,
   whether it is *usage* (scales with load), *capacity* (scales with what you provisioned) or *fixed*.
2. `make estimate` and `make estimate SCENARIO=finops/scenarios/after.yaml`. Change one price in
   `finops/prices.yaml` (check it on the AWS pricing page for your region) and see what moves.

## Tuesday: right-sizing

**Study:** [tutorials/right-sizing.md](tutorials/right-sizing.md).

1. `make rightsize SAMPLE=1`. Read why orders gets a *raise*.
2. With a cluster that has run `make load` for a day: port-forward Prometheus and `make rightsize`.
3. Read the diff in `deploy/helm/sre-shop/values.yaml`. What happens to the HPA (target 70% of the
   request) when catalog's CPU request drops from 50m to 15m? (Troubleshooting #6.)

## Wednesday: Karpenter, Spot and Graviton

**Study:** [tutorials/karpenter-spot-graviton.md](tutorials/karpenter-spot-graviton.md).

1. Read `infra/envs/lab/karpenter.tf` and `k8s/karpenter/nodepool.yaml` line by line.
2. In `terraform.tfvars` uncomment the week 10 profile (Graviton system node group, `enable_karpenter`),
   `make up`, `make addons karpenter`, deploy the shop with `scheduling.preferSpot=true`.
3. `make nodes`: which pods landed where? Scale orders to 10 replicas and watch Karpenter add a node;
   scale back and watch consolidation remove it (`kubectl -n kube-system logs deploy/karpenter -f`).
4. Spot drill: `kubectl drain` the Spot node while `make load` runs. Did any request fail?

## Thursday: the rest of the bill

**Study:** [tutorials/cost-optimisation-playbook.md](tutorials/cost-optimisation-playbook.md).

1. Athena query 5 from week 9 (NAT hours vs bytes). Are image pulls going through the NAT?
2. Look at retention: Prometheus (`--storage.tsdb.retention.time`), Loki, CloudWatch control-plane logs.
   What is each worth to you, and what does it cost?
3. `make cost` after `make down`: is anything left? (Karpenter instances are now listed.)

## Friday: interview practice

[interview-questions.md](interview-questions.md), [troubleshooting.md](troubleshooting.md).
Prepare a 2-minute story: "I cut our cluster cost by X% without hurting reliability. Here's how."

## Saturday: deliverable

1. `make savings-report` regenerates [finops/reports/before-after.md](../../finops/reports/before-after.md).
2. Replace the estimate with real numbers: a week on the old config, a week on the new one,
   `make cost-report GROUP=service` for each, and paste both tables under the model.
3. Tick the reliability checklist at the end of the report. A saving that breaks the SLO is not a saving.

## Done when

- [ ] `make finops-test rules-test helm-lint` pass; CI green (multi-arch images pushed if you use ECR)
- [ ] Shop pods on Karpenter Spot nodes, platform on Graviton; postgres not on Spot
- [ ] One Spot interruption (drain or FIS) handled with no SLO burn
- [ ] Before/after report with 30%+ cut and the reliability checklist ticked
- [ ] You can explain Savings Plans vs RIs vs Spot, and when each is wrong

## Files changed this week

```
finops/rightsize.py estimate.py savings_report.py prices.yaml scenarios/ reports/before-after.md tests/
infra/envs/lab/karpenter.tf, eks.tf (node_ami_type, SG tag), vpc.tf (subnet tag), variables.tf, terraform.tfvars.example
k8s/karpenter/nodepool.yaml
deploy/helm/sre-shop/values.yaml (requests, scheduling), templates/services.yaml (affinity, nodeSelector, tolerations)
.github/workflows/ci.yml (multi-arch), validate.yml (finops steps)
Makefile (karpenter, rightsize, estimate, savings-report, nodes-sleep/wake; down cleans Karpenter nodes)
scripts/cost-guard.sh (Karpenter instances)
```

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
