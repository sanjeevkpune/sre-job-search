# Week 5: SLIs, SLOs and error budgets

> **Goal for Saturday:** SLO documents for two services, generated burn-rate alerts that are
> unit-tested, an SLO dashboard, and an error budget policy you could defend in a meeting.

| | |
|---|---|
| **Branch** | `week-05` (built on `week-04`) |
| **New** | `slo/specs/shop.yaml` (3 SLOs), `slo/generate.py` (rules generator), `slo/budget.py` (calculator), `slo/tests/`, `slo/docs/` (2 SLO documents + error budget policy), `slo/sloth/` (same SLOs in Sloth format), generated `files/prometheus/shop-slo.yml`, SLO dashboard, `runbooks/SLOBurnRate.md`, CI job `slo` |
| **Changed** | `ShopHighErrorRate` and `ShopHighLatency` removed: paging on errors/latency now comes from SLO burn rates |
| **Runs free locally** | `make slo-test`, `make budget SLO=99.9`, `make obs-up load` and the SLO dashboard |

## The idea in one picture

```
SLI   = good events / valid events                 e.g. non-5xx /api requests / all /api requests
SLO   = target for the SLI over a window           e.g. 99.5 % over 30 days
Error budget = 1 − SLO                             e.g. 0.5 % of requests may fail (≈ 3 h 36 m of outage)
Burn rate    = observed error ratio / budget        1x = on track to spend exactly the budget in 30 days

          ┌───────────── 30-day budget ─────────────┐
 burn 1x  │████████████████████████████████████████│ spent on day 30   → fine
 burn 6x  │████████ gone on day 5                   │                   → page (6h/30m windows)
 burn 14.4│███ gone in ~2 days                      │                   → page (1h/5m windows)
```

---

## Monday: SLIs and SLOs

**Study:** [tutorials/sli-slo-error-budgets.md](tutorials/sli-slo-error-budgets.md) sections 1–5. Optional reading: Google SRE Book ch. 4, SRE Workbook ch. 2.

1. Read `slo/specs/shop.yaml`. For each SLO answer: what is a good event, what is valid, why is 4xx good?
2. Play with the calculator:
   ```bash
   make budget SLO=99.9
   make budget SLO=99.5 ARGS="--bad 1200 --total 400000"
   make budget SLO=99.99 ARGS="--burn 14.4"
   ```
3. Write the numbers in your notes: allowed downtime per month for 99 %, 99.5 %, 99.9 %, 99.95 %, 99.99 %.

## Tuesday: from spec to rules

**Study:** [tutorials/burn-rate-alerting.md](tutorials/burn-rate-alerting.md).

1. Read `slo/generate.py`. Run `make slo` and read the generated `deploy/helm/sre-shop/files/prometheus/shop-slo.yml`.
2. `make slo-test`. Read `observability/prometheus/tests/slo.test.yml`: why does 0.3 % errors **not** alert?
3. Change `checkout-availability` to 99.95 %, regenerate, and see thresholds change. Revert (CI checks the generated file is in sync with the spec).

## Wednesday: watch budgets burn

1. `make obs-up` and `make load RPS=10 DURATION=3600`. Open Grafana → sre-shop / SLOs and error budgets.
2. Fast burn: `make fault SVC_PORT=8001 BODY='{"error_rate":0.5,"route":"/products"}'`. Within ~5 minutes the 14.4x page condition is true (the 5m and 1h windows both above 7.2 %), then the alert fires after `for: 2m`. Watch the budget panel drop. `make fault-clear`, and watch the 5m window recover first: that is why the short window exists.
3. Latency SLO: `make fault SVC_PORT=8080 BODY='{"latency_ms":400,"latency_rate":0.05}'`. 5 % of requests over 300 ms against a 1 % budget = 5x burn: which alert fires, and after how long? `make fault-clear`.
4. Compare with week 3: would `ShopHighErrorRate` (5 % for 5 min) have fired for scenario 3? (It never looked at latency.)

## Thursday: SLO documents and the error budget policy

**Study:** [tutorials/sli-slo-error-budgets.md](tutorials/sli-slo-error-budgets.md) sections 6–8, [tutorials/slo-tooling.md](tutorials/slo-tooling.md).

1. Read `slo/docs/shop-availability-and-latency.md`, `checkout-availability.md` and `error-budget-policy.md`.
2. Rewrite them in your own words. Change at least one decision and justify it (e.g. exclude 503s caused by planned maintenance, or add a p99 latency SLO).
3. Add an SLO for catalog's `GET /products` in `slo/specs/shop.yaml`. Regenerate, test, check the dashboard.

## Friday: SLOs on EKS and the review meeting

1. (Optional, costs money) `make up addons monitoring` + Argo sync: the chart now ships `PrometheusRule sre-shop-slo`. Confirm in Prometheus → Rules.
2. Role-play a monthly SLO review with yourself: budget remaining per SLO, top 3 consumers (which incidents/drills), decisions according to the policy.
3. Read [interview-questions.md](interview-questions.md) and [troubleshooting.md](troubleshooting.md).

## Saturday: deliverable

- [ ] Two SLO documents (storefront, checkout) in your own words, with SLIs, objectives, rationale, alerting and known gaps
- [ ] Error budget policy with thresholds and actions
- [ ] Burn-rate alerts generated from specs, unit-tested, CI green
- [ ] SLO dashboard screenshot during a fast-burn drill
- [ ] One extra SLO you designed yourself (catalog)

## Docs this week

- [tutorials/sli-slo-error-budgets.md](tutorials/sli-slo-error-budgets.md)
- [tutorials/burn-rate-alerting.md](tutorials/burn-rate-alerting.md)
- [tutorials/slo-tooling.md](tutorials/slo-tooling.md)
- [interview-questions.md](interview-questions.md)
- [troubleshooting.md](troubleshooting.md)

**Next week:** spend the budget on purpose: resilience patterns and chaos experiments.

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
