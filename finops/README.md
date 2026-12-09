# finops/: cost visibility (week 9) and optimisation (week 10)

| File | What it does | Make target |
|---|---|---|
| `showback.py` | Cost per microservice from the Prometheus cost rules (`shop-cost.yml`): $/h, $/month, share, efficiency, idle, node cost, unit cost → [reports/cost-per-service.md](reports/cost-per-service.md) | `make showback` (`SAMPLE=1` offline) |
| `ce_report.py` | AWS bill by tag or service from Cost Explorer, month over month, untagged share | `make cost-report` (`SAMPLE=1` offline) |
| `tag_check.py` | Fails a Terraform plan with AWS resources missing Project / Environment / Owner / CostCenter | `make tag-check` |
| `athena/cur2-queries.sql` | CUR 2.0 queries: by service, by tag, untagged resources, EKS split cost per namespace, NAT hours vs bytes, costs while the lab is down | Athena console |
| `opencost/values.yaml` | OpenCost on the lab cluster, reading the kube-prometheus-stack Prometheus | `make opencost opencost-ui` |
| `rightsize.py` | Week 10: container requests from p95 CPU / max memory over 7 days, with headroom and floors | `make rightsize` (`SAMPLE=1` offline) |
| `estimate.py`, `prices.yaml`, `scenarios/` | Week 10: monthly AWS estimate per scenario from published prices (each price marked verified / partial / assumed) | `make estimate` |
| `savings_report.py` | Week 10 deliverable: before/after report, lever by lever, with sensitivity → [reports/before-after.md](reports/before-after.md) | `make savings-report` |
| `samples/` | Offline inputs for every script (clearly labelled samples, not real bills) | |
| `tests/` | Unit tests | `make finops-test` |

The AWS side (anomaly detection, cost allocation tags, optional CUR 2.0 export) is in
`infra/bootstrap/finops.tf`. The tutorials are in [docs/week-09](../docs/week-09/README.md) and [docs/week-10](../docs/week-10/README.md).

## FinOps log

Record each cost finding and change here: date, what changed, why, expected and measured saving,
SLO impact. It is the history your monthly cost review reads, and the evidence for interview stories.

| Date | Change | Why | Expected $/month | Measured | SLO impact |
|---|---|---|---:|---:|---|
| 2026-12 | Week 10 plan: Graviton system node, Karpenter Spot for the shop, right-sized requests, audit-only control-plane logs | week 9 showback: shop allocated 7% of node cost | -87 (model) | TODO after a week on each config | TODO: SLO dashboard + Spot drill |
