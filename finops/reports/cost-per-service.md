# Cost per microservice (showback)

Source: snapshot finops/samples/prometheus-snapshot.json. Prices and the allocation model are in `deploy/helm/sre-shop/files/prometheus/shop-cost.yml` (see docs/week-09/tutorials/kubernetes-cost-allocation.md).

| Service | $/hour | $/month | Share | CPU used / requested | Memory used / requested | Idle $/month |
|---|---:|---:|---:|---:|---:|---:|
| orders | $0.0650 | $47.42 | 39% | 0.131 / 0.100 cores (131%) | 0.20 / 0.25 GiB (80%) | $0.00 |
| frontend | $0.0515 | $37.57 | 31% | 0.034 / 0.100 cores (34%) | 0.15 / 0.19 GiB (81%) | $1.50 |
| catalog | $0.0515 | $37.57 | 31% | 0.012 / 0.100 cores (12%) | 0.12 / 0.19 GiB (63%) | $2.07 |
| **Total** | **$0.1679** | **$122.55** | 100% | | | **$3.57** |

Shared costs spread over the services above (EKS control plane, NAT): $0.156/hour = $113.88/month.

## The whole cluster

| Line | $/hour | $/month |
|---|---:|---:|
| Worker nodes (capacity priced at the same unit prices) | $0.1788 | $130.52 |
| of which allocated to shop services | $0.0119 | $8.67 |
| of which system pods, monitoring and free capacity | $0.1669 | $121.85 |
| Shared fixed (control plane, NAT) | $0.1560 | $113.88 |

Shop services are allocated 7% of what the nodes cost. The rest is the platform and empty space: a cost to shrink in week 10, not to bill to a team.

## Unit economics

- Orders in the last hour: 900
- Cost per 1,000 orders: $0.1865
- Cost per 1 million requests: $9.3266

## What to look at first

- **catalog** uses 12% of its CPU request. Idle cost is $2.07/month. Right-size the request (week 10).
- **orders** uses 131% of its CPU request: it bursts above what it reserved, so it is under-charged and at risk of CPU throttling. Raise the request.
