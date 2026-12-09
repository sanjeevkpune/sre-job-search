# AWS pricing models an SRE should know

## Compute: four ways to pay for the same instance

| Model | Discount vs on-demand | Commitment | Can be taken away? | Use for |
|---|---|---|---|---|
| **On-demand** | 0% | none | no | spiky, short-lived, unknown |
| **Savings Plans** | up to ~66% (Compute SP) or ~72% (EC2 Instance SP) | $/hour for 1 or 3 years | no | the steady 24x7 baseline |
| **Reserved Instances** | up to ~72% | specific instance family/region, 1 or 3 years | no | databases (RDS, ElastiCache, OpenSearch have RIs, not SPs) |
| **Spot** | typically 60-90% | none | yes, with a 2-minute warning | stateless, fault-tolerant, flexible |

**Savings Plans** are a promise to spend $X/hour on compute for 1 or 3 years. Every hour, usage up to
$X is billed at the discounted rate; above it, on-demand. *Compute Savings Plans* apply across
instance families, sizes, regions, OS, and to Fargate and Lambda. *EC2 Instance Savings Plans* give a
bigger discount but lock the family and region. Payment options: all upfront, partial, no upfront
(smallest discount). Size them from the **lowest** steady usage, not the average: unused commitment
is pure waste. Cost Explorer's recommendations use your last 7, 30 or 60 days.

**Coverage and utilisation** are the two numbers to watch: coverage = share of eligible usage
covered by commitments (target ~70-80% for steady estates), utilisation = share of the commitment
actually used (target ~100%). Low utilisation means you committed too much.

**Spot** sells spare capacity. Prices move slowly with supply and demand per instance type and AZ.
AWS can reclaim the instance with a two-minute interruption notice (plus an earlier *rebalance
recommendation* when risk rises). Rules: be flexible (many instance types and sizes, all AZs), use
the *price-capacity-optimized* allocation strategy (Karpenter does), handle the notice (drain and
reschedule), and never put state on it without replication.

**Why the lab uses no Savings Plan:** it runs a few hours a day. A commitment would be billed 24x7.
At work, the order is: right-size first, then cover the steady baseline with Savings Plans, then
Spot for the flexible top. Committing before right-sizing locks in waste for 1-3 years.

## Graviton (arm64)

AWS's own ARM processors (t4g, m7g/m8g, c7g/c8g, r7g/r8g ...). Typically around 20% cheaper per
instance than the comparable x86 generation and often faster per vCPU for web workloads, so price
per unit of work drops more. In ap-south-1 on the check date, t4g.large was listed at about
$0.045-0.048/h vs $0.0896/h for t3.large.

What it takes: multi-arch container images (`docker buildx --platform linux/amd64,linux/arm64`),
base images and native dependencies that ship arm64 wheels/binaries (Python, Go, Java are usually
fine), and an arm64 AMI type for node groups (`AL2023_ARM_64_STANDARD`). Test performance: burstable
t4g has CPU credits like t3.

## EKS pricing traps

- **Control plane:** $0.10/hour per cluster on standard support. A version past its 14 months of
  standard support moves to **extended support at $0.60/hour**: $438/month instead of $73. Upgrading
  on time is a cost control. Many clusters → consolidate where isolation allows.
- **Nodes:** EC2 + EBS root volumes + (for Fargate) per-pod vCPU/GB prices.
- **Add-ons and data:** NAT, load balancers, cross-AZ traffic between pods, CloudWatch logs.

## Network: the hidden third of many bills

- **NAT gateway**: per hour per gateway *and* per GB processed. Everything from private subnets to the
  internet *and to AWS public endpoints* (ECR, S3, STS ...) goes through it unless you add VPC endpoints.
  S3 and DynamoDB **gateway endpoints are free**; interface endpoints cost per hour per AZ plus per GB,
  so they pay off only above some traffic volume. Compute it before adding five of them to a lab.
- **Cross-AZ data transfer**: charged in both directions. Chatty services spread over 3 AZs pay for it;
  topology-aware routing in Kubernetes keeps traffic in-zone when possible.
- **Internet egress**: per GB out. CloudFront in front often lowers it.

## Storage

- **gp3 over gp2**: about 20% cheaper per GB, with baseline IOPS and throughput you set separately.
- **Snapshots** pile up silently: lifecycle policies (Data Lifecycle Manager).
- **S3 storage classes** and lifecycle rules; Intelligent-Tiering when access is unpredictable.
- **Orphans**: unattached EBS volumes, old AMIs, Elastic IPs not attached to anything (charged).

## Observability is a cost centre too

CloudWatch Logs ingestion per GB, metrics per custom metric, high-cardinality labels in Prometheus
(memory), log retention. Decide retention by what you actually query: 7 days hot, longer in S3.
