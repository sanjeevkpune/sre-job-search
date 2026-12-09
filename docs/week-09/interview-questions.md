# Week 9 interview questions with model answers

**1. What is FinOps, and where does an SRE fit?**
A practice where engineering, finance and product share responsibility for cloud spend and make trade-offs with data, in three repeating phases: Inform (visibility, allocation), Optimize (pay less for the same value), Operate (keep it that way with policy and automation). SREs own the platform that creates most shared cost, have the observability skills to measure it, and can price reliability decisions: what an SLO, a replica or a retention period costs.

**2. How would you find out what each team's services cost on a shared EKS cluster?**
Two layers. For AWS resources: a required tag set (Project, Environment, Owner, CostCenter) via Terraform default_tags, checked in CI, activated as cost allocation tags, reported in Cost Explorer. Inside the cluster: allocate node cost to workloads by max(requests, usage) × a per-core and per-GiB price, plus a written rule for shared costs (control plane, NAT, monitoring, idle). Tooling: OpenCost/Kubecost, or AWS split cost allocation data in CUR 2.0, or Prometheus recording rules for a simple version. Reconcile the total with the bill, then publish showback per team.

**3. Why max(requests, usage) and not just usage?**
Requests are reserved: the scheduler holds that capacity even if the pod idles, so nobody else can use it. Charging usage only rewards over-requesting. Charging requests only lets bursting pods use spare capacity for free. Max of the two charges for both.

**4. What's the difference between showback and chargeback? Which first?**
Showback reports costs to teams without moving money; chargeback bills their budgets. Start with showback: it builds awareness and lets you fix allocation accuracy and agree shared-cost rules before real money is at stake. Chargeback with 70% accuracy creates disputes instead of savings.

**5. How do you handle shared costs?**
Identify them (control plane, NAT, load balancers, monitoring, support plan, idle capacity), then pick and document a rule: proportional to each team's direct cost, even split, fixed keys, or keep them as a visible platform line. Proportional is the usual default. Whatever you choose, make it transparent and stable so teams can predict their bill.

**6. What is unit economics and why does it matter more than the total?**
Cost per unit of business value: per order, per active user, per million requests. Totals rise with growth, which is fine; unit cost tells you whether efficiency is improving. In this lab: `cost:usd_per_1k_orders:1h`, with an alert when it doubles against its 7-day average.

**7. Design a tagging strategy.**
Few mandatory keys with allowed values: Environment, Owner/Team, CostCenter, Project/Application, optionally Component. Apply through IaC default tags, validate in CI before apply (tag_check on the plan JSON), enforce with Organizations tag policies and SCPs on `aws:RequestTag` for key resource types, activate as cost allocation tags, measure the untagged share monthly (target under 5%), and handle untaggable costs with cost categories.

**8. A tag is on all resources but doesn't show in Cost Explorer. Why?**
It isn't activated as a cost allocation tag, or it was activated recently: activation is not retroactive and takes up to 24 hours. Also check the key's exact case (tags are case-sensitive: `costcenter` ≠ `CostCenter`) and that the resources are in the payer's view (management account activates tags for the organisation).

**9. Cost Explorer vs CUR: when do you use which?**
Cost Explorer for interactive questions and quick trends by service, tag or account, 13 months of history, API at $0.01 per request. CUR 2.0 for line-item, hourly, resource-level detail, all tags, EKS/ECS split cost data, and for feeding your own BI or Athena queries. Cost Explorer for "what changed this month", CUR for "which pod on which node cost what each hour".

**10. Unblended, amortized, net: which do you report?**
Unblended for usage-driven engineering views (cost of what ran, at the rate that applied). Amortized once you have Savings Plans or RIs with upfront fees: it spreads the commitment across the period, so daily costs are realistic. Net amortized after discounts for finance-facing numbers. Always state which one you show.

**11. How would you get alerted on a cost spike before the month-end bill?**
AWS Budgets on actual and forecast spend; Cost Anomaly Detection per service and per cost category, routed to the owning team; and in-cluster, PromQL alerts on unit cost or on idle cost that fire in hours, not days. Treat cost alerts like any alert: owner, severity (usually a ticket), runbook.

**12. Your cluster's services only add up to 7% of the node cost. What does that mean?**
Most of what you pay for is platform pods (DNS, CNI, monitoring) and empty capacity. Common in small or over-provisioned clusters. Actions: right-size and bin-pack nodes (smaller or fewer instances, Karpenter consolidation), check monitoring's own footprint, then right-size pod requests. It also shows why pod right-sizing alone saves little until nodes shrink.

**13. How do you price CPU and memory separately when you pay per instance?**
Split the instance-hour price by a ratio (OpenCost's defaults are roughly 7.5:1 per core vs per GiB, or derive it from instance families that differ only in memory), check that cores × CPU price + GiB × RAM price ≈ instance price, and keep the convention stable. Or let OpenCost price each node from the provider's price list.

**14. What costs can't be allocated by tags, and how do you handle them?**
Support plans, taxes, some data transfer, Savings Plan/RI fees, Marketplace, shared networking, and costs inside a shared resource (pods on a node). Use cost categories with rules, split cost allocation data for containers, and a documented proportional rule for the rest.

**15. How does EKS split cost allocation data work?**
Turned on in Billing preferences, it adds rows to CUR 2.0 that divide each EC2 instance's cost across the pods that ran on it, by max(reserved, used) CPU and memory, with namespace, workload and optionally pod-label tags. `split_line_item_split_cost` is the pod's share, `split_line_item_unused_cost` is the node's unused capacity spread over the pods. It's finance-grade because it starts from the actual bill.

**16. How would you report the cost of reliability, e.g. a 99.99% SLO vs 99.9%?**
List what the higher SLO requires (more replicas, multi-AZ or multi-region, more on-call, more expensive data stores), cost each from the allocation data, and compare with the cost of the extra downtime the lower SLO allows (revenue per minute × extra minutes, plus support cost). Present it as a business decision with both numbers.

**17. How do you make engineers care about cost?**
Put their numbers where they already look: a cost panel on their service dashboard, cost per service in the weekly review, PR comments with estimated cost of infra changes (e.g. Infracost), unit-cost alerts as tickets. Celebrate savings and frame cost as an efficiency/quality metric, not blame.

**18. How do you validate a cost model?**
Unit tests on the arithmetic (we use promtool tests with known series), reconciliation with the bill for a day (sum of allocations + idle + shared ≈ EC2 + EKS + NAT in Cost Explorer), comparison with a second tool (OpenCost), and spot checks by hand for one service.

**19. What does Cost Anomaly Detection need to work well?**
History (about 10 days to learn a baseline), monitors scoped to how the organisation is run (per service, per linked account, per cost category or tag), a threshold that avoids noise (absolute and percentage impact), and routing to owners with a triage runbook. It works daily, so it complements, not replaces, budgets and in-cluster alerts.

**20. Walk me through a cost spike investigation.**
Cost Explorer daily, grouped by service, find the day; then by usage type within the service (instance hours? NAT bytes? data transfer? requests?); then by tag or resource ID in the CUR. Correlate with deploys, scaling events, traffic and incidents. Common culprits: retry storms or log loops (CloudWatch ingest), NAT bytes from pulling images or S3 without endpoints, forgotten load tests or GPU instances, snapshots piling up. Fix, then add a guardrail (alert, policy, lifecycle rule).
