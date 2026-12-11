# Week 3: Metrics, dashboards and first alerts

> **Goal for Saturday:** a "shop health" Grafana dashboard built on the golden signals,
> plus symptom-based alerts that are unit-tested, routed by severity and linked to runbooks.

| | |
|---|---|
| **Branch** | `week-03` (built on `week-02`) |
| **New code** | `apps/shopcommon/shopcommon/metrics.py` (RED + dependency metrics), business metrics in each service, `/metrics` endpoints |
| **New config** | `deploy/helm/sre-shop/files/prometheus/` (recording + alert rules), `files/dashboards/` (generated), `templates/monitoring.yaml` (ServiceMonitor, PrometheusRule, dashboard ConfigMap), `observability/` (Prometheus, Alertmanager, Grafana, kube-prometheus-stack values, rule tests), `runbooks/`, `scripts/loadgen.py` |
| **Runs free locally** | `make obs-up` then `make load` → http://localhost:3000 |

## What you build

```
           scrape /metrics every 15 s
  ┌──────────────┐  ◄──────────────── frontend, catalog, orders, postgres-exporter, cAdvisor
  │  Prometheus  │── recording rules ─► service:http_errors:ratio_rate5m …
  │  (TSDB)      │── alert rules ─────► Alertmanager ── group/route/inhibit ──► webhook (alert-sink → week 7: incident bot)
  └──────┬───────┘
         │ PromQL
  ┌──────▼───────┐
  │   Grafana    │  sre-shop / Overview  (golden signals, RED, dependencies, business)
  └──────────────┘  sre-shop / Service detail ($service: per route, heatmap, USE)
```

On EKS the same rules and dashboards are delivered by the Helm chart as `PrometheusRule` and a dashboard `ConfigMap`, and scraped through `ServiceMonitor`s by kube-prometheus-stack.

---

## Monday: Prometheus and the metrics model

**Study:** [tutorials/prometheus-and-promql.md](tutorials/prometheus-and-promql.md) sections 1–4.

**Lab:**
1. `make obs-up`, open Prometheus http://localhost:9090 → Status → Targets. All jobs should be UP.
2. `curl -s localhost:8002/metrics | grep -v '^#' | head -40`: find a counter, a gauge and a histogram.
3. In the Prometheus UI, run and explain each:
   ```promql
   up
   http_requests_total
   rate(http_requests_total[5m])
   sum by (service) (rate(http_requests_total[5m]))
   ```
4. Start traffic: `make load RPS=10 DURATION=600` and watch the graphs move.

## Tuesday: instrumenting code (RED, USE, golden signals)

**Study:** [tutorials/instrumenting-services.md](tutorials/instrumenting-services.md).

1. Read `apps/shopcommon/shopcommon/metrics.py` and the business metrics in `catalog/app/main.py` and `orders/app/main.py`.
2. Run `make test`: the new tests prove labels use route templates, not raw IDs.
3. **Exercise:** add a counter `frontend_page_views_total` to the `/` endpoint. Add a test. Rebuild with `make obs-up`.
4. **Cardinality drill:** temporarily change `route_template()` to return `request.url.path`, rebuild, run the loadgen junk traffic, then query `count(http_requests_total)`. Watch the series count grow with every random ID. Revert.

## Wednesday: PromQL and recording rules

**Study:** [tutorials/prometheus-and-promql.md](tutorials/prometheus-and-promql.md) sections 5–8.

1. Work through the PromQL cookbook in the tutorial against your running stack.
2. Read `deploy/helm/sre-shop/files/prometheus/shop-recording.yml`. For every rule, run its `expr` by hand, then query the recorded name and compare.
3. Compute p95 latency of `GET /api/products` by hand with `histogram_quantile`.

## Thursday: Grafana dashboards as code

**Study:** [tutorials/grafana-dashboards.md](tutorials/grafana-dashboards.md).

1. Open Grafana http://localhost:3000 (admin/admin) → Dashboards → sre-shop → Overview and Service detail.
2. Read `observability/grafana/build_dashboards.py`. Add a panel "Orders revenue per hour" using `shop:revenue_usd:rate1h`, run `make dashboards`, restart Grafana (`docker compose ... restart grafana`) and see it appear.
3. **Failure drill while watching the dashboard:**
   ```bash
   docker compose -f deploy/compose/docker-compose.yml stop catalog      # dependency down
   # watch: frontend 503s, orders dependency errors, orders/min → 0
   docker compose -f deploy/compose/docker-compose.yml start catalog
   ```
   Write down how long each panel took to show the problem and why (scrape interval + `rate[5m]` window).

## Friday: alerting

**Study:** [tutorials/alerting-and-alertmanager.md](tutorials/alerting-and-alertmanager.md).

1. Read `shop-alerts.yml` and `observability/alertmanager/alertmanager.yml`.
2. Run the rule unit tests: `make rules-test` (needs `promtool`; CI runs them too). Add a test case for `ShopHighLatency`.
3. Fire a real alert: stop catalog for 6 minutes. Watch Prometheus → Alerts (inactive → pending → firing), Alertmanager UI (grouping), and `docker compose ... logs -f alert-sink` for the webhook JSON.
4. Silence it in the Alertmanager UI for 10 minutes, then expire the silence.
5. Read the runbooks in `/runbooks`. Improve one with what you learned in the drill.

**On EKS (optional, costs money):** `make up addons monitoring`, then sync the shop with Argo CD (values-lab has `monitoring.enabled: true`). `make grafana` opens Grafana with the shop dashboards plus the default Kubernetes dashboards. `make down` afterwards. See [tutorials/kube-prometheus-stack.md](tutorials/kube-prometheus-stack.md).

## Saturday: deliverable

- [ ] Overview dashboard shows rate, errors, latency (p50/p95/p99), saturation and business panels
- [ ] Alerts: availability (`ShopServiceDown`), errors, latency, dependency, business; each with severity, summary, description and runbook
- [ ] Alert rules unit-tested with promtool (CI green)
- [ ] Alertmanager routes `page` and `ticket` differently; `ShopServiceDown` inhibits noisy follow-up alerts
- [ ] Screenshot of the dashboard during the catalog-down drill, with your notes on detection time
- [ ] Interview questions read out loud

## Docs this week

- [tutorials/prometheus-and-promql.md](tutorials/prometheus-and-promql.md)
- [tutorials/instrumenting-services.md](tutorials/instrumenting-services.md)
- [tutorials/grafana-dashboards.md](tutorials/grafana-dashboards.md)
- [tutorials/alerting-and-alertmanager.md](tutorials/alerting-and-alertmanager.md)
- [tutorials/kube-prometheus-stack.md](tutorials/kube-prometheus-stack.md)
- [interview-questions.md](interview-questions.md)
- [troubleshooting.md](troubleshooting.md)

**Next week:** metrics tell you *that* something is wrong. Logs and traces tell you *where* and *why*.

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
