# ShopProductOutOfStock

| | |
|---|---|
| **Severity** | info (business team, never pages) |
| **Owner** | merchandising |
| **Dashboard** | sre-shop / Overview → Business |

## What it means
A product has had zero stock for 5 minutes. Not an outage: checkouts for it return 409 by design.

## Triage
Is it real (sold out) or a data problem (stock reset by a catalog restart: in-memory stock, chaos finding F5)?
Compare `catalog_reservations_total` with `orders_total{result="placed"}`.

## Mitigate
Business: restock or hide the product. If stock was reset by a restart, restore it and raise the
priority of moving stock to the database.
