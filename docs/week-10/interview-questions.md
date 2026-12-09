# Week 10 interview questions with model answers

**1. You're asked to cut a Kubernetes platform's cost by 30%. Where do you start?**
Measure first: allocation per team and service, idle (requested but unused) cost, node utilisation, and the fixed lines (control plane, NAT, load balancers, logs). Then work down by return on effort: turn off unused things (non-prod schedules, orphans), right-size requests so nodes can shrink, consolidate nodes (Karpenter), Graviton and Spot for suitable workloads, commitments for the steady baseline, then network and observability spend. Every change goes through an SLO check, one at a time, with a before/after measured on the bill.

**2. Requests vs limits: how do they affect cost and reliability?**
Requests drive scheduling and therefore how many nodes you buy. Limits cap usage: CPU over the limit is throttled (latency), memory over the limit is OOM-killed. Over-requesting wastes money; under-requesting overpacks nodes and causes throttling and evictions. Common policy: CPU requests without CPU limits, memory request plus a memory limit.

**3. How do you right-size a workload?**
From at least a week of data: CPU request around p95 usage plus headroom, memory request from max working set plus headroom (memory isn't compressible), skip tiny changes, apply through Git one service at a time, watch the SLO. Re-tune HPA targets because they're a percentage of the request. VPA in recommendation mode or a script like ours gives the numbers.

**4. Karpenter vs Cluster Autoscaler?**
Cluster Autoscaler changes the size of predefined node groups. Karpenter launches individual instances chosen per pending pod set from a wide list (any family, size, arch, Spot or on-demand), and consolidates by removing or replacing under-used nodes with cheaper ones. It usually bin-packs better, reacts faster and makes Spot easy. Cluster Autoscaler is simpler and cloud-agnostic.

**5. How do you run production workloads on Spot safely?**
Only stateless, replicated workloads; PDBs and topology spread so one reclaimed node is a fraction of capacity; graceful shutdown within two minutes; interruption handling (Karpenter's SQS queue or the Node Termination Handler); broad instance diversification and price-capacity-optimized allocation; on-demand fallback; and tested with a real interruption (FIS) while watching the SLO.

**6. Savings Plans vs Reserved Instances vs Spot?**
Savings Plans: commit $/hour for 1-3 years, flexible across instance families (Compute SP) or fixed family/region for more discount (EC2 Instance SP); for the steady baseline. RIs: capacity-specific commitments, still the way to discount RDS, ElastiCache, OpenSearch. Spot: no commitment, deepest discount, can be reclaimed. Order: right-size, commit to the floor, Spot for the flexible top.

**7. How much should you commit to Savings Plans?**
To the steady minimum of eligible usage after right-sizing, not the average; start around 60-80% coverage and grow it, track coverage and utilisation monthly. Committing before optimising locks waste in for years. Watch planned migrations (to Graviton, to Fargate) that change what's eligible: Compute SPs follow you, EC2 Instance SPs don't.

**8. What does moving to Graviton involve?**
Multi-arch images (buildx), checking native dependencies and base images for arm64, arm64 AMIs for nodes, a canary on arm64 nodes with performance and error comparison, then broadening. Typically about 20% lower price for similar or better performance. Symptoms of missing arm64 images: `exec format error`.

**9. What are the hidden costs in an EKS bill?**
NAT gateway hours and data processing (including traffic to ECR/S3 without endpoints), cross-AZ data transfer between pods, load balancers per Service/Ingress, CloudWatch Logs ingestion from control-plane and container logs, EBS volumes and snapshots, the control-plane fee per cluster, and extended support when the Kubernetes version lags (six times the standard fee).

**10. How would you reduce NAT gateway cost?**
See whether it's hours or bytes (CUR usage types). For bytes: S3/DynamoDB gateway endpoints (free), interface endpoints for ECR/STS etc. where the traffic volume justifies their hourly cost, image pull-through cache, smaller images. For hours: fewer NATs only where you accept the reduced AZ resilience. Don't remove per-AZ NATs in production without pricing the outage risk.

**11. How do you make sure a cost cut doesn't hurt reliability?**
State the expected impact on the SLO for each change, change one thing at a time, watch burn-rate alerts and dashboards, run the chaos experiments and a Spot interruption drill, and keep a rollback. Report savings and SLO attainment together.

**12. What's consolidation in Karpenter and what can go wrong?**
Karpenter removes empty nodes and replaces under-used ones with cheaper ones by draining pods. Risks: too much churn (pods restart often), PDBs blocking it (a PDB with minAvailable equal to replicas blocks every drain), pods with `karpenter.sh/do-not-disrupt` or local storage pinning nodes. Tune with `consolidateAfter`, disruption budgets and schedules.

**13. Your HPA started scaling out far more after you lowered CPU requests. Why?**
HPA CPU targets are a percentage of the request. Lower the request and the same absolute usage is a higher percentage. Re-set the target or scale on a better signal (RPS, latency, queue depth).

**14. How do you handle non-production environments?**
Schedules (scale to zero nights and weekends), ephemeral per-PR environments with TTLs, smaller instance types and single-AZ, Spot everywhere, shorter retention, and showback so owners see what their environments cost. Often 50-70% of non-prod cost disappears.

**15. How do you prioritise optimisation work?**
A backlog with estimated monthly saving, effort, risk and owner; sort by saving per effort with risk as a filter. Quick wins first (orphans, schedules, gp3), structural changes next (Karpenter, Graviton), commitments last. Report delivered vs estimated savings.

**16. What does "unit cost went down but total cost went up" mean?**
Usually healthy growth: more orders served more efficiently. Report both. The opposite (unit cost up, total flat) is the warning sign: efficiency is dropping.

**17. How would you reduce observability cost without going blind?**
Drop or sample low-value logs, shorten hot retention and archive, cap metric cardinality and drop unused series at scrape, use recording rules, tail-sample traces keeping errors and slow requests, and enable only the control-plane log types you use. Check alerting and incident needs before cutting anything.

**18. When is it worth paying more for reliability?**
When the expected cost of downtime (revenue per minute × extra downtime + support + reputation) exceeds the extra spend: per-AZ NAT gateways, extra replicas, multi-region for critical paths. The SLO and error budget make that decision explicit.

**19. What did you measure in this project and what was the result?**
A model-based before/after on published ap-south-1 prices: $255 to $168 a month always-on (34% less), $51 with office hours. Lever by lever: nodes consolidated onto Graviton + Spot (most of it), logs and NAT bytes (small). Sensitivity: without Spot it's 26%; extended support would more than double the bill. The next step is to confirm it against Cost Explorer after a week on each config.

**20. How do you stop savings from eroding?**
Operate-phase guardrails: budgets and anomaly detection per team, unit cost alerts, tagging checks in CI, Karpenter limits, policy (e.g. no gp2, no untagged resources), cost estimates on infrastructure PRs, monthly reviews, and upgrades on schedule.
