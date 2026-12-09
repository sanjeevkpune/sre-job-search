# OpenCost (and how it compares)

## What it is

OpenCost is a CNCF project (originally the open-source core of Kubecost) that allocates Kubernetes
cost to namespaces, workloads, pods, labels and more. It reads Prometheus for usage and requests,
gets node prices from the cloud provider's pricing API (or a custom price sheet), and exposes:

- a **UI** and an **HTTP API** (`/allocation`, `/assets`) for cost by any Kubernetes dimension and time window;
- **Prometheus metrics** such as `node_total_hourly_cost`, `node_cpu_hourly_cost`,
  `node_ram_hourly_cost`, `pv_hourly_cost`, `container_cpu_allocation`, `container_memory_allocation_bytes`
  that you can graph in Grafana next to everything else;
- the **FinOps Open Cost and Usage Specification (FOCUS)**-aligned view across clusters and clouds in newer releases.

Its allocation rule is the one from the previous tutorial: max(request, usage) per container,
priced per node, with idle shown separately and shared costs configurable.

## Install on the lab

```bash
make opencost       # helm upgrade --install opencost opencost/opencost -n opencost -f finops/opencost/values.yaml
make opencost-ui    # UI http://localhost:9090, API http://localhost:9003
```

`finops/opencost/values.yaml` points OpenCost at the existing kube-prometheus-stack
(`kps-prometheus.monitoring:9090`) instead of installing a second Prometheus, and enables a
ServiceMonitor with `release: kps` so its metrics are scraped.

API examples:

```bash
# cost per namespace, last 24 h, in one window
curl -s 'localhost:9003/allocation?window=24h&aggregate=namespace&accumulate=true' | jq '.data[0] | map_values(.totalCost)'
# per deployment in the shop namespace
curl -s 'localhost:9003/allocation?window=24h&aggregate=controller&filter=namespace:"shop"&accumulate=true' \
  | jq '.data[0] | map_values({cpu: .cpuCost, ram: .ramCost, eff: .totalEfficiency})'
```

## Reconciling OpenCost with our Prometheus rules

Expect them to differ. Explain each gap:

| Reason | Effect |
|---|---|
| OpenCost prices each node from the AWS price list (or Spot feed); we use one constant | small differences on-demand; large on Spot |
| Shared costs: we add $0.156/h; OpenCost shows idle and cluster management separately | our per-service numbers are higher |
| OpenCost includes PV cost; our rules don't | OpenCost higher for postgres |
| Window: our rules are instant rates; OpenCost sums over the window | compare over the same 24 h |
| Container scope: our rules cover only the shop's app containers | OpenCost also has sidecars, init containers |

Within 10-20% after accounting for these is good. The real check is against the bill: sum of all
namespaces + idle + cluster management in OpenCost should be close to EC2 + EKS in Cost Explorer for
the same day.

## Choosing a tool

| | Own Prometheus rules | OpenCost | Kubecost (commercial) | AWS split cost data (CUR) |
|---|---|---|---|---|
| Cost | free | free | free tier, paid enterprise | S3 + Athena cents |
| Prices | constants you set | cloud price API, custom sheet | + RI/SP/Spot reconciliation with bill | the actual bill |
| Latency | seconds | minutes | minutes | hours to a day |
| Alerting | native (PromQL) | via its metrics | built in | build it yourself |
| Multi-cluster | per Prometheus | per cluster | yes | all clusters, one table |
| Best for | understanding, unit-cost alerts | team showback | chargeback at scale | finance-grade allocation |

A common, sensible combination: OpenCost or Kubecost for engineers' day-to-day view, CUR split cost
data as the monthly source of truth for finance, and a few PromQL unit-cost alerts like ours.
