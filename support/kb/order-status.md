# "Where is my order?"

**Category:** order-status-query  **Applies to:** shop customers  **Last reviewed:** 2026-12-09

## Check
Order lookup in the admin portal by order id or email: status `confirmed`, `shipped` (with carrier tracking) or `failed`.

## Fix
- `confirmed` < 2 business days: normal, share the expected dispatch date.
- `shipped`: share the tracking link.
- `failed` but the customer was charged: tell them the charge is released automatically within 5 business days; create a P3 refund-request ticket if it's older.

## Tell the customer
"Your order <id> is <status>. <tracking link or expected date>."

## Escalate to L2 when
The order doesn't exist although the customer has a confirmation email (data problem), or several customers report missing orders on the same day (possible incident: check `#incidents`).
