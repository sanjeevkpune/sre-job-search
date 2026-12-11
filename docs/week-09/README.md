# Week 9: Cost visibility (FinOps "Inform")

> **Goal for Saturday:** a cost per microservice dashboard, plus a showback report you could send
> to the service owners: what each service costs per hour and per month, how much of that is
> reserved but unused, what the platform itself costs, and the cost of one thousand orders.
> You cannot optimise what you cannot see. Week 10 cuts the bill using what you build here.

| | |
|---|---|
| **Branch** | `week-09` (built on `week-08`) |
| **New** | Prometheus cost model `files/prometheus/shop-cost.yml` (prices, max(requests, usage) allocation, idle, shared costs, node cost, unit economics, `ShopUnitCostRegression` alert) with promtool tests; Grafana dashboard **sre-shop / Cost**; `finops/` (showback report, Cost Explorer report, Terraform tag check, CUR 2.0 Athena queries, OpenCost values, samples, tests); `infra/bootstrap/finops.tf` (cost anomaly detection, cost allocation tags, optional CUR 2.0 export with EKS split cost data) |
| **Changed** | `CostCenter` default tag and `Component` tags in `infra/envs/lab`; chart `PrometheusRule` `sre-shop-cost`; CI job `finops` |
| **Deliverable** | Grafana **sre-shop / Cost** + [finops/reports/cost-per-service.md](../../finops/reports/cost-per-service.md) regenerated from your own cluster |
| **Runs free locally** | the Prometheus model, dashboard and all scripts (with samples). Cost Explorer API calls cost $0.01 each; CUR and Athena cost cents. |

## The idea in one picture

```
            AWS bill (what you pay)                         Kubernetes (who used it)
 ┌───────────────────────────────────────┐      ┌──────────────────────────────────────────┐
 │ Cost Explorer ── by service / by tag  │      │ requests (kube-state-metrics)            │
 │ CUR 2.0 ── every line item, hourly ──►│Athena│ usage (cAdvisor)                         │
 │   + EKS split cost: pod-level cost    │      │   │                                      │
 │ Budgets + Anomaly detection ── email  │      │   ▼ max(requests, usage) x unit price    │
 └──────────────▲────────────────────────┘      │ + share of control plane, NAT            │
                │ tags: Project, Environment,   │ = cost per service ──► Grafana, showback │
                │ Owner, CostCenter, Component  │ ÷ orders = cost per 1,000 orders ──► alert│
 Terraform default_tags + tag_check.py in CI    └──────────────────────────────────────────┘
```

Two views of the same money. The bill is the truth for the total. The cluster model is the truth
for who used it. They must reconcile within a margin you can explain.

---

## Monday: FinOps foundations and the AWS bill

**Study:** [tutorials/finops-foundations.md](tutorials/finops-foundations.md), [tutorials/aws-billing-and-tagging.md](tutorials/aws-billing-and-tagging.md).

1. Open Billing and Cost Management, Cost Explorer. Group the last 3 months by Service, then by
   Usage type. Write down your top 5 lines and what each one is (EC2 BoxUsage, NatGateway-Hours, ...).
2. Read `infra/bootstrap/finops.tf`. Apply it (`make bootstrap` or `terraform -chdir=infra/bootstrap apply`):
   it adds anomaly detection right away (daily email digest to `alert_email`).
3. Read the tagging section of the tutorial. Which of your resources would show as `(untagged)` today?

## Tuesday: tagging that holds up

1. Read `infra/envs/lab/providers.tf` (default_tags) and the `Component` tags in `vpc.tf`, `eks.tf`, `ecr.tf`.
2. `python3 finops/tag_check.py finops/samples/plan-missing-tags.json`. Read why each finding fails.
3. With AWS: `make up`, then `make tag-check` on a real plan. Next day, set
   `enable_cost_allocation_tags = true` in bootstrap and apply. Tags only show in billing from activation onward.
4. `make cost-report SAMPLE=1`, then live after a day: `make cost-report GROUP=tag:Component`.

## Wednesday: cost per microservice in Prometheus

**Study:** [tutorials/kubernetes-cost-allocation.md](tutorials/kubernetes-cost-allocation.md).

1. Read `deploy/helm/sre-shop/files/prometheus/shop-cost.yml` top to bottom. Every number has a comment.
2. `make rules-test`. Read `observability/prometheus/tests/cost.test.yml` and redo one expected value by hand.
3. Locally: `make obs-up load`, open Grafana, **sre-shop / Cost**. Compose has no requests, so
   allocated = used and idle is 0. Note the numbers anyway.
4. On EKS: `make monitoring`, deploy the shop, run load for 30 minutes, open the same dashboard.
   Now requests exist: look at the idle column and "Allocated to shop / node cost".

## Thursday: OpenCost and the CUR

**Study:** [tutorials/opencost.md](tutorials/opencost.md).

1. `make opencost opencost-ui`. Compare OpenCost's `shop` namespace cost with
   `sum(service:cost_total:usd_per_hour)`. Explain the difference (shared costs? node price? Spot?).
2. Optional, cents: `enable_cur_export = true` in bootstrap, enable "Split cost allocation data" for
   EKS in Billing preferences. Next day, create the Athena table and run `finops/athena/cur2-queries.sql`.
   Query 4 is the AWS-native version of what you built on Wednesday.

## Friday: interview practice

[interview-questions.md](interview-questions.md), [troubleshooting.md](troubleshooting.md).
Prepare a 2-minute answer to "how would you find out what each team's services cost?".

## Saturday: deliverable

1. With the cluster loaded for at least an hour:
   `python3 finops/showback.py --prometheus http://localhost:9090 --out finops/reports/cost-per-service.md --save-snapshot finops/samples/my-snapshot.json`
   (port-forward `svc/kps-prometheus 9090` first). The committed report is from the sample snapshot.
2. Screenshot **sre-shop / Cost**. Write three sentences under the report: the most expensive service,
   the biggest waste, and what the platform overhead means for a cluster this small.
3. Keep the snapshot: week 10 is measured against it.

## Done when

- [ ] `make rules-test finops-test runbook-lint` pass; CI green
- [ ] Every Terraform-managed resource carries Project, Environment, Owner, CostCenter (`make tag-check`)
- [ ] Anomaly detection subscription applied; budget alert from week 1 still active
- [ ] You can explain max(requests, usage), idle cost, shared cost and unit cost without notes
- [ ] Showback report from your own cluster, with your three sentences

## What the sample report says (and why it matters)

From [finops/reports/cost-per-service.md](../../finops/reports/cost-per-service.md), a 2-node t3.large lab:
the three shop services are allocated about **7%** of what the nodes cost. Workloads cost about
$9 a month; the platform (nodes mostly empty or running monitoring, control plane, NAT) costs about
$240. That is normal for a lab, and it is the most common real finding too: in small and
medium clusters, idle capacity and fixed overheads dominate. Right-sizing pods (catalog at 12% of
its CPU request) saves little until you also shrink or bin-pack the nodes. That is week 10.

## Files changed this week

```
deploy/helm/sre-shop/files/prometheus/shop-cost.yml     cost model + ShopUnitCostRegression
deploy/helm/sre-shop/files/dashboards/shop-cost.json    generated by observability/grafana/build_dashboards.py
deploy/helm/sre-shop/templates/monitoring.yaml          PrometheusRule sre-shop-cost
observability/prometheus/tests/cost.test.yml            promtool unit tests
finops/                                                 showback.py, ce_report.py, tag_check.py, athena/, opencost/, samples/, reports/, tests/
infra/bootstrap/finops.tf                               anomaly detection, cost allocation tags, CUR 2.0 export
infra/envs/lab/{providers,variables,vpc,eks,ecr}.tf     CostCenter + Component tags
runbooks/ShopUnitCostRegression.md
```

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
