# AWS billing tools and a tagging strategy

## The tools, from quick to deep

| Tool | What it is for | Latency | Cost | In this repo |
|---|---|---|---|---|
| **Billing dashboard / Bills** | the invoice, by service and region | ~daily | free | |
| **AWS Budgets** | alert when actual or forecast spend crosses a threshold | ~8 h | first 2 budgets free | week 1 `aws_budgets_budget.monthly` |
| **Cost Anomaly Detection** | ML on daily spend per service; email/SNS on unusual jumps | ~daily | free | `infra/bootstrap/finops.tf` |
| **Cost Explorer** | interactive charts, group/filter by service, tag, account, usage type; 13 months (up to 38 with multi-year data) | up to 24 h | UI free; API $0.01 per request | `finops/ce_report.py` |
| **Data Exports (CUR 2.0)** | every line item, hourly, resource IDs, tags, EKS/ECS split cost; Parquet to S3; query with Athena | a few times a day | S3 + Athena scan | `finops.tf` (optional), `finops/athena/` |
| **Cost Optimization Hub / Compute Optimizer** | recommendations (right-size, Savings Plans) | daily | free | week 10 |

Rule of thumb: Budgets and anomaly detection on day one (they are the smoke alarm). Cost Explorer
for questions. CUR + Athena when you need resource-level or Kubernetes-level detail, or to feed
your own dashboards.

## Cost Explorer: reading it like an SRE

- **Group by Service**, then drill into the top one with **Group by Usage type**. Usage types are
  the real line items: `APS3-BoxUsage:t3.large` (EC2 hours in Mumbai), `APS3-NatGateway-Hours`,
  `APS3-NatGateway-Bytes`, `APS3-EBS:VolumeUsage.gp3`, `APS3-DataTransfer-Out-Bytes`.
  (`APS3` is ap-south-1's billing prefix.)
- **Group by Tag: Component**. `No tag key: Component` is your untagged spend.
- Switch the metric: **Unblended** for "what did today's usage cost", **Amortized** once you have
  Savings Plans or RIs.
- Filter out **Credits** and **Refunds** (charge type) or a credit makes a month look cheap.
- Daily granularity + a 30-day range is the quickest way to see "when did this start?".

The API version (`finops/ce_report.py`):

```python
ce = boto3.client("ce", region_name="us-east-1")
ce.get_cost_and_usage(
    TimePeriod={"Start": "2026-10-01", "End": "2026-12-10"},   # End is exclusive
    Granularity="MONTHLY", Metrics=["UnblendedCost"],
    GroupBy=[{"Type": "TAG", "Key": "Component"}],
    Filter={"Not": {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Credit", "Refund"]}}},
)
```

Tag groups come back as `"Component$network"`; an empty value after `$` means untagged.

## Cost Anomaly Detection

A **monitor** says what to watch (here: each AWS service, `DIMENSIONAL`/`SERVICE`; you can also
monitor a cost category, a tag or a linked account). A **subscription** says who hears about it and
above what impact (`ANOMALY_TOTAL_IMPACT_ABSOLUTE >= 5` USD), how often (`DAILY` email digest or
`IMMEDIATE` via SNS). It needs about 10 days of history before it is useful. Route anomalies like
alerts: to the team that owns the cost, with a runbook ("what changed?").

## CUR 2.0 (Data Exports)

The Cost and Usage Report is the most detailed billing data AWS gives you: one row per resource
per hour per usage type. CUR 2.0 is the current version, created with **Data Exports**:

- fixed schema (columns don't appear and disappear like legacy CUR), SQL-selectable columns;
- tags in one map column `resource_tags` (and `cost_category`) instead of hundreds of columns;
- **split cost allocation data** for EKS and ECS: AWS divides each EC2 instance's cost across the
  pods (tasks) on it, by max(reserved, used) CPU and memory, and adds
  `split_line_item_split_cost` and `split_line_item_unused_cost` rows tagged with namespace and
  workload. Turn it on in Billing preferences ("Split cost allocation data", Amazon EKS); it can
  also import Kubernetes pod labels as cost allocation tags.

`finops.tf` creates the S3 bucket with a policy for `bcm-data-exports.amazonaws.com`, and the export
(Parquet, hourly, resources, split cost). Then Athena with partition projection on
`billing_period` (see `finops/athena/cur2-queries.sql`). Always filter on `billing_period`: Athena
bills per TB scanned. Use `element_at(resource_tags, 'user_component')`, not `resource_tags['...']`,
because a missing key makes the subscript form fail the whole query.

## A tagging strategy that survives contact with reality

**Pick few required keys, make them mandatory, automate them.**

| Key | Example | Why |
|---|---|---|
| `Project` | `sre-lab` | which product/workload |
| `Environment` | `lab`, `prod` | prod vs non-prod split is the first question finance asks |
| `Owner` | team or handle | who to ask; who gets the anomaly |
| `CostCenter` | `sre-learning` | maps to finance's chart of accounts |
| `Component` | `network`, `cluster`, `registry` | splits one project's bill by layer (optional key) |
| `ManagedBy` | `terraform` | finds click-ops resources (not a cost key) |

How to make it stick:
1. **default_tags** in every Terraform AWS provider (`infra/envs/lab/providers.tf`): one place,
   every resource.
2. **Check before apply**: `finops/tag_check.py` on `terraform show -json` fails the pipeline on
   missing or invalid tags. Cheaper than finding out in next month's bill.
3. **Prevent at the org level**: AWS Organizations **tag policies** (standardise keys and values,
   can enforce on some resource types) and **SCPs** with `aws:RequestTag` conditions to deny
   creating untagged resources. Tag policies report non-compliance; SCPs block.
4. **Activate** the keys as cost allocation tags (`aws_ce_cost_allocation_tag`). Activation is
   not retroactive, and a key can only be activated after it has appeared on a resource in billing.
5. **Accept that some cost cannot be tagged**: support plan, tax, some data transfer, the
   Savings Plan fee. Allocate those with **cost categories** or a written rule.
6. **Tag propagation gaps**: EBS volumes and ENIs created by EKS nodes, load balancers created by
   the AWS Load Balancer Controller, snapshots. Use the module's launch-template tag
   specifications, controller `--default-tags`, and Kubernetes split cost data for the rest.

Measure it: untagged share per month (`ce_report.py` prints it). Under 5% is good.
