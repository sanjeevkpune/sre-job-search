# Week 9 command reference: cost visibility (tagging, CUR, OpenCost, showback)

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile`, the `finops/` scripts, `finops/README.md` and the CI workflow.
Earlier weeks: [1](../week-01/commands.md) · [2](../week-02/commands.md) · [3](../week-03/commands.md) ·
[4](../week-04/commands.md) · [5](../week-05/commands.md) · [6](../week-06/commands.md) ·
[7](../week-07/commands.md) · [8](../week-08/commands.md).

- `SAMPLE=1` runs a report on saved data in `finops/samples/`: free, no AWS or cluster needed.
- ⚠️ Cost Explorer API calls cost about $0.01 each. Athena charges per TB scanned.

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make showback` | Cost per microservice from the Prometheus cost model: usage, requests, idle share, efficiency, cost per 1,000 orders. `PROM=` sets the URL; `SAMPLE=1` uses the saved snapshot. | `python3 finops/showback.py --prometheus <PROM>` (or `--sample finops/samples/prometheus-snapshot.json`) |
| `make cost-report` ⚠️ | The real AWS bill from Cost Explorer, grouped by tag or service. `GROUP=tag:Component` or `GROUP=service`, `MONTHS=3`; `SAMPLE=1` offline. | `python3 finops/ce_report.py --group-by <GROUP> --months <N>` |
| `make tag-check` | Fails if any AWS resource in the lab's Terraform plan is missing a required tag. | `terraform -chdir=infra/envs/lab plan -out=tf.plan`, `terraform -chdir=infra/envs/lab show -json tf.plan > plan.json`, `python3 finops/tag_check.py plan.json` |
| `make finops-test` | Tests the showback, Cost Explorer and tag-check scripts. | `python3 -m pytest -q finops/tests` |
| `make opencost` | Installs OpenCost, reading the kube-prometheus-stack Prometheus. | `helm repo add opencost https://opencost.github.io/opencost-helm-chart`, `helm repo update`, `helm upgrade --install opencost opencost/opencost -n opencost --create-namespace -f finops/opencost/values.yaml --wait` |
| `make opencost-ui` | Opens OpenCost: UI at http://localhost:9090, API at http://localhost:9003. | `kubectl -n opencost port-forward svc/opencost 9003 9090` |

---

## 2. The finops scripts directly

| Command | What it does |
|---|---|
| `python3 finops/showback.py --prometheus http://localhost:9090 --out finops/reports/cost-per-service.md --save-snapshot finops/samples/my-snapshot.json` | Writes the report to a file (`--out`) and saves the raw query results (`--save-snapshot`) so you can rerun it offline later. |
| `python3 finops/ce_report.py --print-request` | Shows the Cost Explorer API request it would send, without sending it (free). |
| `python3 finops/ce_report.py --metric AmortizedCost` | Uses amortised cost, which spreads Savings Plans and reserved-instance fees over the period. Default is `UnblendedCost`. |
| `python3 finops/tag_check.py finops/samples/plan-missing-tags.json` | Runs the tag check on a sample plan with missing tags, to see what a failure looks like. |
| `python3 finops/tag_check.py plan.json --require Project,Environment,Owner,CostCenter` | Overrides the list of required tag keys. |
| `aws ce get-cost-and-usage --time-period Start=<yyyy-mm-01>,End=<yyyy-mm-01> --granularity MONTHLY --metrics UnblendedCost --group-by Type=TAG,Key=Component` ⚠️ | The CLI form of what `ce_report.py` asks Cost Explorer (it uses boto3, `ce:GetCostAndUsage`, served from us-east-1). |

---

## 3. Terraform for cost data

| Command | What it does |
|---|---|
| `make bootstrap` / `terraform -chdir=infra/bootstrap apply` | Applies the bootstrap changes: cost anomaly detection, cost allocation tags and (optional) the CUR 2.0 export to S3. |
| `terraform show -json <planfile>` | Turns a saved plan into JSON that scripts can read. `tag_check.py` reads it. |
| `terraform apply` | Applies the new default tags (`CostCenter`) and per-component tags to the lab. |

## 4. Athena over the CUR 2.0 export (`finops/athena/cur2-queries.sql`)

Run these in the Athena console after the first export lands in S3 (up to 24 hours). Always filter on
`billing_period` so Athena scans one month, not all of them.

| Query | What it answers |
|---|---|
| Query 0 (DDL) | Creates the table over the Parquet export, partitioned by billing period. |
| Query 1 | This month by AWS service. Should match Cost Explorer's Service view to the cent. |
| Queries by `element_at(resource_tags, 'user_component')` | Cost per component tag, the same grouping as `make cost-report GROUP=tag:Component`. |
| EKS split cost allocation queries | Cost per Kubernetes namespace and workload, from AWS's own split of node costs. |

---

## 5. Prometheus cost model and OpenCost

| Command | What it does |
|---|---|
| `make obs-up load` | Local stack with traffic, so the cost recording rules have data. |
| `make monitoring` then `make opencost opencost-ui` | The same on EKS, plus OpenCost to compare with. |
| `kubectl -n monitoring port-forward svc/kps-prometheus 9091:9090` and `make showback PROM=http://localhost:9091` | Runs the showback against the cluster's Prometheus. Port 9091, because OpenCost's UI already uses 9090. |
| `kubectl -n shop get prometheusrule` | Checks the chart's cost rules (`sre-shop-cost`) are on the cluster. |
| `curl -s 'localhost:9003/allocation?window=24h&aggregate=namespace&accumulate=true' \| jq '.data[0] \| map_values(.totalCost)'` | OpenCost's API: total cost per namespace over 24 h. |
| `curl -s 'localhost:9003/allocation?window=24h&aggregate=controller&filter=namespace:"shop"&accumulate=true' \| jq '.data[0] \| map_values({cpu: .cpuCost, ram: .ramCost, eff: .totalEfficiency})'` | Cost and efficiency per deployment in `shop`. Compare with `make showback`. |
| `promtool test rules` / `make rules-test` | Includes the new `cost.test.yml`, which checks the cost recording rules. |
| `make rules-test finops-test runbook-lint` | Everything that must pass before you push this week's changes. |

---

## 6. Daily safety

| Command | What it does |
|---|---|
| `make cost` | Lists anything still billing by the hour. |
| `make down` ⚠️ | Destroys the lab at the end of the day. |

## 7. CI (`validate.yml`, new `finops` job)

| Command | What it does |
|---|---|
| `pip install pytest ruff pyyaml`, `ruff check finops` | Lints the finops scripts. |
| `pytest -q finops/tests` | Runs their tests. |
| `python3 finops/showback.py --sample ... > /dev/null` and `python3 finops/ce_report.py --sample ... > /dev/null` | Checks both reports still run on the sample data. |
| `python3 -c "import yaml; yaml.safe_load(open('finops/opencost/values.yaml'))"` | Checks the OpenCost values file is valid YAML. |
