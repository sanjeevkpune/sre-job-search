# Cost per microservice on Kubernetes

The bill says "EC2: $130". Kubernetes runs ten services on those instances. Who used the $130?
This tutorial walks through the model in `deploy/helm/sre-shop/files/prometheus/shop-cost.yml`.
It is the same model OpenCost, Kubecost and AWS split cost allocation use, small enough to read.

## Step 1: a price for a unit of CPU and a unit of memory

Nodes are billed per instance-hour, but pods consume cores and GiB. So split the instance price:

```
t3.large, ap-south-1, on-demand: $0.0896/h for 2 vCPU + 8 GiB
OpenCost-style split (CPU:RAM price ratio per unit ≈ 7.5:1):
  CPU  $0.0291 per core-hour   ->  2 x 0.0291 = 0.0582
  RAM  $0.0039 per GiB-hour    ->  8 x 0.0039 = 0.0312
                                     total     = 0.0894 ≈ 0.0896
```

The split is a convention. What matters is that it adds back up to the instance price and that
everyone uses the same one. Mixed instance families or Spot? Use a weighted average, or let
OpenCost price each node individually.

## Step 2: what a service "used": max(requests, usage)

```
service:cost_allocated = max( requests x price , usage x price )
```

- **Requests** are reserved: the scheduler keeps that capacity for the pod whether it uses it or
  not. Nobody else can be scheduled there, so the owner pays for it.
- **Usage above requests** (bursting) comes out of the node's spare capacity. Charging it stops a
  team from setting tiny requests to look cheap.
- Memory uses the working set (`container_memory_working_set_bytes`), the number the OOM killer looks at.

In PromQL, a per-series max of two vectors:

```promql
(service:cost_requests:usd_per_hour >= on (service) service:cost_usage:usd_per_hour)
or service:cost_usage:usd_per_hour
```

The comparison keeps request-cost rows that are at least the usage-cost; `or` fills in the
usage-cost for every service that was dropped. Compose has no requests at all, so the left side is
empty and every service falls through to usage.

## Step 3: idle cost

```
service:cost_idle = max(requests - usage, 0) x price
```

Reserved, paid for, unused. The right-sizing backlog for week 10, sorted by dollars. Don't chase
zero: requests should cover p95-ish usage plus headroom, so some idle is the price of reliability.

## Step 4: shared costs

Costs no service owns: the EKS control plane ($0.10/h), the NAT gateway, and in a fuller model the
monitoring stack and idle node capacity. Options:

| Rule | How | Fair when |
|---|---|---|
| **Proportional** (used here) | each service gets shared x its share of allocated cost | services are similar in shape |
| Even | shared / number of services | costs really are per-tenant (e.g. one ALB each) |
| Fixed key | agreed percentages | finance needs predictability |
| Don't distribute | report as a platform line | showback early on: keep it visible, don't blur it |

```promql
service:cost_allocated:usd_per_hour
+ service:cost_allocated:usd_per_hour / scalar(sum(service:cost_allocated:usd_per_hour))
  * scalar(cost:shared_fixed:usd_per_hour)
```

## Step 5: the rest of the nodes

`cost:node_capacity:usd_per_hour` prices the nodes' capacity with the same unit prices.
`cost:cluster_unallocated:usd_per_hour` is nodes minus the shop's allocated cost: system pods
(CoreDNS, kube-proxy, the VPC CNI), the monitoring stack, and empty space. In the sample report the
shop gets 7% of node cost. That is the honest headline of most small clusters: **the platform and
the empty space cost more than the workloads**. It is why week 10 starts with node right-sizing and
bin-packing, not with shaving 10m of CPU off a pod.

## Step 6: unit economics

```promql
cost:usd_per_1k_orders:1h = sum(service:cost_total:usd_per_hour)
                            / (sum(rate(orders_total{result="placed"}[1h])) * 3600) * 1000
```

Cost per 1,000 orders falls when traffic grows on the same capacity, and rises when a release gets
heavier or someone scales up and forgets. `ShopUnitCostRegression` alerts (ticket, not page) when
it doubles against its own 7-day average for 2 hours, and only when there is real traffic (low
volume makes unit cost meaningless).

## Testing a cost model

Cost rules are code. `observability/prometheus/tests/cost.test.yml` feeds known series to
`promtool test rules` and checks the dollars to six decimal places: requests winning, usage winning,
idle, shared split, compose path, node capacity, unit cost. Change a price or a formula and the test
tells you what moved. Do the arithmetic for one case by hand once: it is the best way to own the model.

## Limits of this model (say these in an interview)

- One price for all nodes: no Spot vs on-demand, no Savings Plan discount, no GPU.
- No storage (PVs/EBS), load balancers or data transfer per service.
- Shared costs are a constant, not measured.
- Doesn't reconcile itself to the bill. OpenCost (next tutorial) and CUR split cost data fill these
  gaps; the value of this version is that you understand every line, and can test and alert on it.
