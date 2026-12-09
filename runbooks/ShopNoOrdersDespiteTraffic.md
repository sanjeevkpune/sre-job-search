# ShopNoOrdersDespiteTraffic

| | |
|---|---|
| **Severity** | page |
| **Dashboard** | Overview → Business → Orders / min |

## What it means
People are using the shop but **zero** orders succeeded in 15 minutes. This catches failures that HTTP-level alerts miss: e.g. every product out of stock, a frontend JavaScript bug, or orders returning 4xx for every request.

## Triage
1. `sum by (result) (rate(orders_total[15m]))`: are orders failing (which `result`?) or not arriving at all?
2. Not arriving → frontend: open the site, try to buy, check browser console; frontend logs for `/api/orders`.
3. `out_of_stock` → all stock gone: `catalog_stock_units`. In this lab stock is in memory and resets on restart: `kubectl -n shop rollout restart deploy/catalog`.
4. `dependency_failed` → see ShopDependencyFailing.

## Mitigate
Depends on the cause above. Communicate early: this is revenue-impacting.
