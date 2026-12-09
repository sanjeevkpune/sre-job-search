# SLO document: checkout (orders service)

| | |
|---|---|
| **Service** | orders, `POST /orders` |
| **Owner** | shop-team |
| **Status** | Approved (lab) · review every quarter |
| **Spec** | [`slo/specs/shop.yaml`](../specs/shop.yaml) |

## Why a separate SLO for checkout

Checkout is where revenue happens. It is a small share of traffic (about 10 % in the load generator),
so a total checkout outage can hide inside the storefront-wide availability SLI: 100 % of orders failing
is only about 10 % of all `/api/*` requests. A journey-specific SLO with a stricter objective catches it.

## SLI

| | |
|---|---|
| Good | `POST /orders` that did not return 5xx |
| Valid | every `POST /orders` |
| Source | orders `http_requests_total{route="/orders", method="POST"}` |

409 (out of stock) and 404 (unknown product) are **good** for this SLI: the system behaved correctly.
Out-of-stock rates are tracked as a business metric (`orders_total{result="out_of_stock"}`) and routed to the business team.

A 503 caused by catalog being down is **bad**: from the customer's view checkout failed, whoever's fault it was.

## Objective

**99.9 % over 30 days**: about 43 minutes of full checkout outage per month.

| Burn alert | Error ratio threshold |
|---|---|
| 14.4x / 1h+5m (page) | > 1.44 % |
| 6x / 6h+30m (page) | > 0.6 % |
| 3x / 1d+2h (ticket) | > 0.3 % |
| 1x / 3d+6h (ticket) | > 0.1 % |

## Dependencies and their implied targets

Checkout calls catalog (stock reservation) and Postgres in series. For checkout to reach 99.9 %, each
hard dependency must be better than 99.9 %, because availabilities multiply:
0.9995 (catalog) × 0.9995 (Postgres) ≈ 0.999. Either make the dependencies more reliable, or make
checkout less dependent on them (retries with backoff, a queue for order writes: week 6 topics).

## Error budget policy

[error-budget-policy.md](error-budget-policy.md) applies, with one addition: if checkout's remaining budget
falls below 25 %, any change touching orders, catalog or the database needs a rollback plan in the PR.
