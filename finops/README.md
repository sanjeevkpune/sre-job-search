# finops/: cost visibility (week 9) and optimisation (week 10)

| File | What it does | Make target |
|---|---|---|
| `showback.py` | Cost per microservice from the Prometheus cost rules (`shop-cost.yml`): $/h, $/month, share, efficiency, idle, node cost, unit cost → [reports/cost-per-service.md](reports/cost-per-service.md) | `make showback` (`SAMPLE=1` offline) |
| `ce_report.py` | AWS bill by tag or service from Cost Explorer, month over month, untagged share | `make cost-report` (`SAMPLE=1` offline) |
| `tag_check.py` | Fails a Terraform plan with AWS resources missing Project / Environment / Owner / CostCenter | `make tag-check` |
| `athena/cur2-queries.sql` | CUR 2.0 queries: by service, by tag, untagged resources, EKS split cost per namespace, NAT hours vs bytes, costs while the lab is down | Athena console |
| `opencost/values.yaml` | OpenCost on the lab cluster, reading the kube-prometheus-stack Prometheus | `make opencost opencost-ui` |
| `samples/` | Offline inputs for every script (clearly labelled samples, not real bills) | |
| `tests/` | Unit tests | `make finops-test` |

The AWS side (anomaly detection, cost allocation tags, optional CUR 2.0 export) is in
`infra/bootstrap/finops.tf`. The tutorials are in [docs/week-09](../docs/week-09/README.md).

## FinOps log

Record each cost finding and change here: date, what changed, why, expected and measured saving,
SLO impact. It is the history your monthly cost review reads, and the evidence for interview stories.

| Date | Change | Why | Expected $/month | Measured | SLO impact |
|---|---|---|---:|---:|---|
| | | | | | |
