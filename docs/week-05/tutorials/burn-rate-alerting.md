# Tutorial: Multi-window, multi-burn-rate alerting

## 1. Why threshold alerts fall short

`error ratio > 5 % for 5 minutes` (week 3) has two problems:
- **Slow leaks never fire:** 1 % errors for days burns a 99.5 % budget twice over, but never crosses 5 %.
- **Short blips page:** a 6-minute spike to 6 % pages at 3 a.m. though it used only a tiny part of the budget.

Alerts should fire on **how fast the budget is being spent**, which is what threatens the SLO.

## 2. Burn rate

```
burn rate = error ratio over a window / (1 − SLO)
```

- 1x: on track to spend exactly the whole budget by the end of the window.
- 14.4x: a 30-day budget would last 30 × 24 / 14.4 = 50 hours. In 1 hour, 2 % of the budget is gone.

Budget consumed during an alert window: `burn rate × window / SLO window`. 14.4 × 1 h / 720 h = 2 %.

## 3. The recommended set (Google SRE Workbook, ch. 5)

| Severity | Long window | Short window | Burn rate | Budget consumed | Detection time for a total outage |
|---|---|---|---|---|---|
| Page | 1 h | 5 m | 14.4 | 2 % | ~2 min |
| Page | 6 h | 30 m | 6 | 5 % | ~5 min |
| Ticket | 1 d | 2 h | 3 | 10 % | ~10 min |
| Ticket | 3 d | 6 h | 1 | 10 % | ~25 min |

- **Long window** = significance: only fires if enough budget has really been burned.
- **Short window** (1/12 of the long one) = reset: once the problem is fixed, the short window drops fast, so the alert resolves within minutes instead of staying red for an hour.
- Both conditions must be true (`and`).

## 4. How our generator builds it

For each SLO in `slo/specs/shop.yaml`, `slo/generate.py` writes:

```yaml
- record: slo:sli_error:ratio_rate1h            # one per window: 5m 30m 1h 2h 6h 1d 3d 30d
  expr: (sum(rate(bad[1h])) or vector(0)) / sum(rate(total[1h]))
  labels: { slo: shop-availability, service: frontend, objective: "0.995" }

- alert: SLOErrorBudgetBurn
  expr: |
    slo:sli_error:ratio_rate1h{slo="shop-availability"} > 0.072      # 14.4 × 0.005
    and
    slo:sli_error:ratio_rate5m{slo="shop-availability"} > 0.072
  for: 2m
  labels: { severity: page, slo: shop-availability, burn_rate: "14.4", long_window: 1h, ... }
```

For a latency SLI the error ratio is `1 − (requests in bucket le="0.3") / (all requests)`.

Notes:
- `or vector(0)` makes the numerator 0 instead of "no data" when there were no errors at all.
- Rates over 1d, 3d and 30d on raw counters are expensive at scale. Production setups compute short-window rules from raw data and longer windows from recorded rules (`avg_over_time` of the 5m ratio), or use a tool (Sloth, Pyrra) that does this for you.
- `for:` adds a small extra delay to avoid alerting on a single evaluation.

## 5. Testing

`observability/prometheus/tests/slo.test.yml`:
- 10 % errors → the 14.4x page fires by minute 10.
- 0.3 % errors (inside a 0.5 % budget) → nothing fires after more than 3 hours.
- Budget remaining is computed correctly for dashboards.

## 6. Low-traffic services

With 10 requests an hour, one failure is a 10 % error ratio and pages instantly. Options: synthetic traffic to raise the baseline, minimum-request guards (`and sum(rate(total[1h])) > N`), time-based SLIs, or longer windows only.

## 7. Routing

Burn alerts carry `severity: page|ticket`, so the Alertmanager routes from week 3 work unchanged. `ShopServiceDown` still inhibits them for the same `service`.
