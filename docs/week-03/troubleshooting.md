# Week 3 troubleshooting scenarios

### 1. Target shows DOWN in Prometheus → Targets
- **Read the error column:** `connection refused` (nothing on that port), `context deadline exceeded` (slow or network blocked), `server returned HTTP status 404` (wrong path), `no such host` (DNS/service name).
- **Fix:** compose: service name and container port 8080; k8s: ServiceMonitor `port: http` must match the Service port *name*.

### 2. ServiceMonitor exists but no target appears (k8s)
- **Cause:** label selector mismatch. Prometheus selects ServiceMonitors with `release: kps`; ServiceMonitor selects Services with `app: <name>`.
- **Check:** `kubectl get prometheus -n monitoring -o yaml | grep -A3 serviceMonitorSelector`; `kubectl -n shop get svc --show-labels`.
- **Also:** `serviceMonitorNamespaceSelector` restricting namespaces.

### 3. PrometheusRule not loaded
- **Check:** Prometheus UI → Rules. Missing → `ruleSelector` label mismatch. Present with error → `kubectl -n monitoring logs prometheus-kps-prometheus-0 -c prometheus | grep -i rule`.
- **Prevent:** `promtool check rules` in CI (done).

### 4. Graph says "No data" but the service is busy
- Query `up{job="orders"}` first. Then the raw metric without functions. Then check the time range and the `$service` variable. A recording rule only has data from the time it was created.

### 5. `rate()` returns nothing or looks jagged
- Window too small for the scrape interval: `rate(x[30s])` with 15 s scrapes has ≤ 2 points. Use ≥ 4× the scrape interval.

### 6. p95 latency is flat at exactly 0.1 or 0.5
- `histogram_quantile` interpolates within buckets. Values stuck at a boundary mean the buckets are too coarse there. Add buckets near your thresholds (changing buckets changes series: note the deploy).

### 7. Prometheus OOMKilled / restarting
- **Diagnose:** Status → TSDB status → top series by metric and label; `topk(10, count by (__name__)({__name__=~".+"}))`.
- **Cause:** high-cardinality label (raw path, user id, pod IP churn).
- **Fix:** remove the label in code, or drop it at scrape time with `metric_relabel_configs` / ServiceMonitor `metricRelabelings`; raise memory as a stop-gap.

### 8. Alert expression is true but the alert never fires
- Pending longer than you waited (`for:`), minimum-traffic guard not met, evaluation failure (Rules page shows error), or label mismatch in the `and`.

### 9. Alert fires in Prometheus but no notification
- **Check in order:** Alertmanager UI shows it? → silenced or inhibited? → which route matched (`amtool config routes test`)? → receiver errors in Alertmanager logs (`notify` errors, webhook 4xx/5xx, Slack token).
- Prometheus → Status → Runtime: Alertmanager discovered?

### 10. Same alert notifies dozens of times
- `group_by` too fine (e.g. by pod) → group by alertname+service. `repeat_interval` too short.

### 11. Alerts flap firing/resolved every few minutes
- Threshold near normal values, window too short, no `for:`, no minimum-traffic guard. Week 5 burn-rate alerts with two windows solve most flapping.

### 12. Grafana dashboard missing after restart
- Compose: provisioning path or mount wrong; JSON invalid (`python3 -m json.tool file.json`). k8s: ConfigMap label/namespace, sidecar logs.

### 13. CPU looks low but latency is high
- CPU throttling: average usage below the limit but bursts hit the CFS quota. Check `container_cpu_cfs_throttled_periods_total` ratio. Raise or remove the CPU limit; keep requests.

### 14. Counters drop to zero after deploy
- Normal: process restart resets counters. `rate` handles it. Raw counter graphs look wrong; always graph `rate`.

### 15. Business alert `ShopNoOrdersDespiteTraffic` fires in the lab every morning
- Catalog stock is in memory and the loadgen drains it overnight → every order `out_of_stock`. That is the alert working. Restart catalog to refill stock, or route `out_of_stock`-only situations to the business team (a nice routing exercise).
