# Week 10: before/after cost report

**Result:** the always-on lab drops from **$255** to **$168** a month (**34% less**, target 30%). Run only during study hours and it is **$51** (**80% less**). Same shop, same SLOs, same alerts.

Prices: `finops/prices.yaml`, ap-south-1, checked 2026-12-09. This is a model of the lines the architecture changes. Confirm it with Cost Explorer (`make cost-report`) after a week on each configuration and replace the estimate with the bill.

## Before and after

| Item | Before: week 9 lab, always on | After: Graviton + Karpenter Spot + right-sizing, always on | After + office hours (10 h x 22 weekdays) |
|---|---:|---:|---:|
| EC2 2 x t3.large on-demand | 130.82 | - | - |
| EC2 1 x t4g.large on-demand | - | 35.26 | 10.63 |
| EC2 1 x t3.medium spot | - | 12.92 | 3.89 |
| EKS control plane | 73.00 | 73.00 | 22.00 |
| NAT gateway hours | 40.88 | 40.88 | 12.32 |
| NAT data processed | 3.36 | 1.40 | 0.42 |
| EBS gp3 | 3.65 | 3.65 | 1.10 |
| CloudWatch Logs ingest (control plane) | 3.42 | 1.14 | 0.57 |
| **Total $/month** | **255.12** | **168.25** | **50.93** |
| **vs before** | baseline | **34% less** ✅ | **80% less** ✅ |

## Where the savings come from

| Step | $/month | Saved by this step | Cumulative cut |
|---|---:|---:|---:|
| Before | 255.12 | | |
| 1. Right-size requests, consolidate onto 1 Graviton node + 1 small node (on-demand) | 192.27 | 62.85 | 25% |
| 2. Shop node on Spot via Karpenter | 172.49 | 19.78 | 32% |
| 3. Audit-only control-plane logs, image pulls off the NAT | 168.25 | 4.24 | 34% |

The big lever is the nodes: two x86 on-demand nodes that were mostly empty (week 9: the shop was allocated 7% of node cost) become one Graviton node for the platform and one small Spot node for the shop. Right-sizing pod requests matters because it is what lets the shop fit on one small node. On its own it moves only a few dollars.

What did not change: the EKS control plane ($73) and the NAT gateway ($41) are fixed per cluster. At this size they are now over two thirds of the bill. The only lever left for them is time: `make down` when you are not using the lab (third column).

## Sensitivity: does the 30% survive bad luck?

| What if | After $/month | Cut vs before | Meets 30%? |
|---|---:|---:|---|
| As planned | 168.25 | 34% | yes |
| Spot unavailable all month (Karpenter falls back to on-demand) | 188.03 | 26% | **no** |
| Kubernetes version left to slip into extended support | 533.25 | -109% | **no** |
| One NAT gateway per AZ (production-style HA) | 250.01 | 2% | **no** |

Two lessons. Spot is a bonus, not the plan: without it the cut is still close to 30%, and the design (PDBs, spread, Karpenter interruption queue) keeps the shop up when Spot is reclaimed. And extended support costs six times the standard control-plane price: an upgrade you postpone wipes out every other saving. Keeping Kubernetes current is a cost control.

## Right-sizing (pod requests)

| Container | Replicas | CPU p95 / request now -> new | Memory max / request now -> new | $/month saved | Note |
|---|---:|---|---|---:|---|
| catalog | 2 | 11m / 50m -> **15m** | 66Mi / 96Mi -> **96Mi** | +1.49 |  |
| frontend | 2 | 28m / 50m -> **35m** | 84Mi / 96Mi -> **112Mi** | +0.55 | memory request too low: raise (eviction/OOM risk) |
| orders | 2 | 90m / 50m -> **110m** | 118Mi / 128Mi -> **160Mi** | -2.73 | CPU request too low: raise (bursting, throttling risk); memory request too low: raise (eviction/OOM risk) |

Window: 7d. Applying every recommendation costs **$0.69/month more**: the raises buy reliability, the cuts pay for them.

Right-sizing is about accuracy, not only cuts: orders was bursting to 180% of its CPU request and gets a raise. Applied in `deploy/helm/sre-shop/values.yaml`.

## Reliability checks after the change

Run these on the optimised cluster before calling the saving real:

- [ ] `make slo-test` and the SLO dashboard: no burn-rate alert over a day of `make load`
- [ ] `make chaos EXP=catalog-down`: hypothesis still holds (week 6)
- [ ] Spot interruption drill: `kubectl drain` the Spot node (or use FIS `aws:ec2:send-spot-instance-interruptions`); pods move, no 5xx burst beyond the error budget
- [ ] `make nodes`: platform pods on the Graviton node, shop pods on the Karpenter node; postgres not on Spot
- [ ] `make showback`: allocated-to-shop share of node cost went up from 7%

## Prices not yet confirmed for this region

These lines use prices marked `partial` or `assumed` in prices.yaml. Check them on the AWS pricing pages before you quote this report: CloudWatch Logs ingest (control plane), EBS gp3, EC2 1 x t4g.large on-demand, NAT data processed, NAT gateway hours (1).
