# Cost optimisation playbook

A checklist to run against any AWS + Kubernetes estate, ordered by usual return on effort.
For each finding, write: saving per month, effort, risk to reliability, owner. Then do the top of the list.

## 1. Turn off what nobody uses

- Non-prod environments running nights and weekends (schedule them: 50-70% off on their own).
  Lab: `make down`; at work: scale node groups / Karpenter limits to 0 on a schedule, or ephemeral
  environments per pull request that die with the PR.
- Orphans: unattached EBS volumes, old snapshots and AMIs, idle load balancers, unattached Elastic
  IPs, forgotten test clusters (`make cost` lists the lab's).
- Old log groups with "never expire" retention.

## 2. Right-size

- Pods: requests from p95/max usage (`make rightsize`), then nodes from the sum of requests.
- Nodes: Karpenter consolidation; or fewer, larger node groups with the right family (memory-heavy
  → r-family, CPU-heavy → c-family).
- Databases: RDS instance class from CPU/memory/IOPS over 2-4 weeks; Aurora Serverless v2 for spiky.

## 3. Pay less for the same thing

- Graviton for anything that builds for arm64.
- Spot for stateless, replicated, interruptible work (web tiers, CI runners, batch).
- Savings Plans for the steady baseline after steps 1-2. RIs for RDS/ElastiCache/OpenSearch.
- gp3 instead of gp2; S3 lifecycle and storage classes.

## 4. Network

- **NAT**: add the free S3 (and DynamoDB) gateway endpoints first. Interface endpoints (ECR, STS,
  CloudWatch) cost per hour per AZ: worth it when the NAT bytes they replace cost more.
  Lab maths: one interface endpoint in 3 AZs ≈ 3 x $0.01/h x 730 ≈ $22/month; our NAT data is ~$3. Skip.
- One NAT per AZ is the HA design (an AZ outage doesn't cut egress for the others), at 3x the hourly
  cost. Labs: one. Production: per AZ, and that is a deliberate reliability cost.
- **Cross-AZ**: topology-aware routing / `trafficDistribution: PreferClose` on Services keeps calls in-zone.
- Pull images once: a pull-through cache or smaller images (multi-stage builds, slim bases).

## 5. Observability spend

- Logs: drop debug in prod, sample noisy access logs, shorter hot retention, archive to S3.
- Metrics: cardinality budgets (no user IDs or request IDs in labels), drop unused series at scrape
  (`metric_relabel_configs`), recording rules for dashboards instead of raw high-cardinality queries.
- Traces: tail sampling (week 4) keeps errors and slow traces, drops the boring 90%.
- Control-plane logs: enable the types you read (audit for security), not all five.

## 6. Architecture

- Managed services vs self-run: price the operator time too.
- Caching (week 6 stale cache) cuts downstream calls and their compute.
- Batch and async work on Spot/Fargate Spot; serverless for spiky, low-duty-cycle services.
- Fewer, larger clusters where isolation allows: each EKS control plane is $73/month minimum.

## 7. Make it stick (Operate)

- Budgets and anomaly detection per team (week 9), unit cost alerts (`ShopUnitCostRegression`).
- Tag policy + `tag_check.py` in CI; Karpenter EC2NodeClass tags.
- Cost in the PR: estimate infra changes before merge (e.g. Infracost on Terraform plans).
- Monthly review: savings delivered vs planned, new waste found, commitment coverage/utilisation.
- Kubernetes upgrades on schedule: extended support costs 6x the control-plane price.

## The SRE guardrail

Every optimisation gets the same question: *what does this do to the SLO and the error budget?*
Fewer replicas, Spot, smaller nodes, shorter retention, less tracing: each trades reliability or
debuggability for money. Make the trade explicit, measure it (burn rate, chaos experiment, Spot
drill), and roll back if the budget burns.
