# FinOps foundations for SREs

## Why an SRE cares about cost

Reliability and cost are the same trade-off seen from two sides. Every replica, every extra AZ,
every day of log retention buys reliability or debuggability with money. An SRE who can say
"this SLO costs $X a month and loosening it to 99.5% saves $Y" is having the conversation the
business actually needs. Cost is also an operational signal: a sudden jump often means a bug
(a retry storm, a log loop, a forgotten load test), exactly like a latency spike.

## The FinOps Framework in one page

FinOps (the FinOps Foundation's framework) is a practice, not a tool: engineering, finance and
product share responsibility for cloud spend and make trade-offs with data.

**Three phases, repeated continuously:**

| Phase | Question | In this repo |
|---|---|---|
| **Inform** | Who spends what, on what, and is that a lot? | week 9: tags, Cost Explorer, CUR, cost per service, unit cost |
| **Optimize** | How do we pay less for the same value? | week 10: right-sizing, Spot, Savings Plans, scheduling, storage tiers |
| **Operate** | How do we keep it that way? | budgets, anomaly alerts, tag checks in CI, `ShopUnitCostRegression`, reviews |

**Personas:** engineers (make the daily decisions that create cost), FinOps practitioners (data,
tooling, coaching), finance (forecast, budget, accounting), product/business owners (value per
dollar), leadership (policy, targets). SREs sit between engineers and the FinOps team: they own
the platform whose costs are shared.

**Core principles worth quoting in an interview:** teams need to collaborate; everyone takes
ownership of their cloud usage; FinOps data should be accessible and timely; decisions are
driven by the business value of cloud; a centralised team drives FinOps; take advantage of the
variable cost model of the cloud.

## Key vocabulary

- **Showback**: show each team what it costs. No money moves. Builds awareness. Start here.
- **Chargeback**: actually bill teams' budgets. Needs very good allocation accuracy and agreement
  on shared-cost rules, or it starts arguments instead of savings.
- **Allocation**: assigning each dollar to an owner. Direct (tags, accounts, namespaces) or by rule
  (shared costs split proportionally, evenly, or by a fixed key).
- **Shared costs**: things many teams use and nobody owns: the EKS control plane, NAT gateways,
  monitoring, support plans, idle node capacity. Decide the split rule up front and write it down.
- **Unit economics**: cost per business unit: per order, per active user, per 1M API calls,
  per GB processed. The only cost number that stays meaningful while the business grows. A bill
  that doubles while orders triple is good news.
- **Unblended / amortized / net cost**: unblended = what each line cost at its rate that hour.
  Amortized spreads upfront Reserved Instance/Savings Plan fees across the period (use it to see
  the real daily cost of committed usage). Net = after discounts and credits.
- **On-demand / Savings Plans / Reserved Instances / Spot**: pricing models, covered in week 10.
- **Cost allocation tag**: a tag key activated in Billing so it appears in Cost Explorer and the CUR.

## Maturity: crawl, walk, run

| | Crawl | Walk | Run |
|---|---|---|---|
| Allocation | > 50% tagged, accounts per env | > 80% tagged, shared rules written | > 95%, automated, Kubernetes split |
| Reporting | monthly bill review | weekly showback per team | daily dashboards, unit cost per product |
| Anomalies | budget email | anomaly detection | anomalies routed to owning team's queue |
| Forecast | none | spreadsheet | driver-based (orders, users) |

This lab gets you to "walk" with pieces of "run" (cost per service, unit cost alert).

## What good looks like in a review

A 30-minute monthly cost review per team:
1. Total vs budget vs forecast. Trend over 3 months.
2. Unit cost trend. If it rose, why?
3. Top 5 movers (Cost Explorer "biggest change"), each with an owner and an explanation.
4. Untagged share. Target under 5%.
5. Optimisation backlog: estimated savings, effort, status (week 10 builds this).

## Common anti-patterns

- **Cost as finance's problem.** Engineers never see their numbers, so nothing changes.
- **Totals without units.** "We spent 20% more" triggers cuts even when traffic grew 50%.
- **Chargeback too early.** Inaccurate allocation plus real money equals politics.
- **Savings without SLOs.** Cutting replicas below what the error budget allows costs more in
  incidents than it saves. Every optimisation needs a "does the SLO still hold" check.
- **One-off clean-ups.** Without Operate-phase guardrails, waste comes back in a quarter.
