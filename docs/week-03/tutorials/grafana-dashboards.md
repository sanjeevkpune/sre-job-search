# Tutorial: Grafana dashboards

## 1. Concepts

| Concept | Meaning |
|---|---|
| Data source | where queries go (Prometheus here; Loki and Tempo in week 4) |
| Dashboard | JSON document of panels, variables, time range, annotations |
| Panel | one visualisation: time series, stat, gauge, bar, table, heatmap, logs, traces |
| Variable | `$service`, `$datasource`: a drop-down that changes all queries |
| Annotation | event markers on graphs (our deploy markers from `app_info` changes) |
| Provisioning | load data sources and dashboards from files at startup (no clicking) |
| Folder / permissions | organise and restrict |

## 2. Dashboards as code

`observability/grafana/build_dashboards.py` generates the JSON. Why not click and export?
- Reviewed in pull requests like any code.
- Consistent: the same helper builds every panel (units, thresholds, legends).
- Re-creatable: a lost Grafana is restored from Git.

Tools used in industry: Grafonnet (Jsonnet), grafana-foundation-sdk (Go/TS/Python), Terraform's Grafana provider, or plain generated JSON like ours.

Delivery:
- **Compose:** `provisioning/dashboards/dashboards.yml` points Grafana at `/var/lib/grafana/dashboards` (mounted from the chart's `files/dashboards`).
- **Kubernetes:** the chart renders a ConfigMap labelled `grafana_dashboard: "1"`; the Grafana sidecar in kube-prometheus-stack loads it.

## 3. A good service dashboard (top to bottom)

1. **Is it OK?** Stat panels: request rate, error ratio, p95, targets up. Coloured thresholds.
2. **RED per service** time series.
3. **Dependencies:** who calls whom, error ratio and latency per edge.
4. **Saturation (USE):** CPU, memory, throttling, restarts.
5. **Business:** orders/min, stock.

Design rules:
- Units on every panel (`reqps`, `s`, `percentunit`, `bytes`).
- Show percentiles, not averages, for latency: an average hides the slow 5 %.
- Same colours mean the same thing on every dashboard.
- One dashboard per audience: on-call overview vs deep-dive per service vs business.
- Link dashboards to runbooks and vice versa.
- Deploy annotations: most incidents start at a change.

## 4. Reading a latency heatmap

Each column is a time slice; each cell a latency bucket; colour = number of requests. A second band appearing higher up means a subset of requests became slow (e.g. one bad pod, or one slow dependency path), which an averaged line would blur.

## 5. Useful panel settings

- Legend as table with `lastNotNull` and `max`.
- Tooltip mode "multi" to compare series at one moment.
- "Min interval" ≥ scrape interval.
- Transformations (join, organise fields) for tables.
- Panel links / data links: from a service panel to the Service detail dashboard with `?var-service=${__field.labels.service}`.

## 6. Grafana alerting vs Prometheus alerting

Grafana can evaluate alerts itself (and across data sources), but we keep alert rules in Prometheus rule files: version-controlled, unit-tested with promtool, and they keep working when Grafana is down. Many companies do the opposite; know both.

## 7. Troubleshooting

| Problem | Check |
|---|---|
| "No data" | run the query in Prometheus; check the time range; check variable values |
| Dashboard not loaded (compose) | `docker compose logs grafana \| grep -i dashboard`; JSON valid? |
| Dashboard not loaded (k8s) | ConfigMap label `grafana_dashboard: "1"`; sidecar logs: `kubectl -n monitoring logs deploy/kps-grafana -c grafana-sc-dashboard` |
| Data source "prometheus" not found | the dashboard uses `${datasource}` variable; pick it at the top |
| Slow dashboard | heavy queries → recording rules; long time ranges with `[5m]` windows |
