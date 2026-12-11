# Week 3 command reference: Prometheus, PromQL, Grafana, Alertmanager

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile`, `scripts/loadgen.py` and CI. It also lists the PromQL queries the week uses, because in
observability work the queries are the commands you type most.
Earlier weeks: [week 1](../week-01/commands.md), [week 2](../week-02/commands.md).

- Local URLs: Grafana http://localhost:3000, Prometheus http://localhost:9090, Alertmanager http://localhost:9093.
- On EKS, the kube-prometheus-stack release is called `kps`, in namespace `monitoring`.

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make obs-up` | Starts the local shop plus Prometheus, Grafana, Alertmanager and an alert sink. | `docker compose -f deploy/compose/docker-compose.yml -f deploy/compose/docker-compose.observability.yml up -d --build` |
| `make obs-down` | Stops all of it, including the load generator. | the same compose files with `--profile load down` |
| `make load` | Sends steady traffic to the shop so the graphs have data. `RPS`, `DURATION` and `BASE` change it, e.g. `make load RPS=10 DURATION=600`. | `python3 scripts/loadgen.py --base <url> --rps <n> --duration <s>` |
| `make dashboards` | Regenerates the Grafana dashboard JSON from Python, so dashboards are code. | `python3 observability/grafana/build_dashboards.py` |
| `make rules-test` | Checks the alert and recording rules and runs their unit tests. Needs promtool. | `promtool check rules ...` then `promtool test rules` for each test file |
| `make monitoring` | Installs kube-prometheus-stack (Prometheus Operator, Prometheus, Alertmanager, Grafana, node-exporter, kube-state-metrics) on EKS. | `helm repo add prometheus-community ...`, `helm repo update`, `helm upgrade --install kps prometheus-community/kube-prometheus-stack -n monitoring --create-namespace -f observability/k8s/kube-prometheus-stack-values.yaml --wait --timeout 10m` |
| `make grafana` | Opens Grafana from the cluster at http://localhost:3000 (admin / admin-lab-only). | `kubectl -n monitoring port-forward svc/kps-grafana 3000:80` |

On EKS the order is `make up addons monitoring`, and `make down` at the end of the day.

---

## 2. Looking at metrics

| Command | What it does |
|---|---|
| `curl -s localhost:8002/metrics \| grep -v '^#' \| head -40` | Shows the raw metrics orders exposes, without the `# HELP` and `# TYPE` comment lines. This text is what Prometheus scrapes. |
| `python3 scripts/loadgen.py --base http://localhost:8080 --rps 5 --duration 300` | The load generator: browses products and places orders at a fixed rate. |
| `python3 -m json.tool file.json` | Checks a JSON file (such as a dashboard) is valid and pretty-prints it. |

---

## 3. Prometheus and promtool

| Command | What it does |
|---|---|
| `promtool check config prometheus.yml` | Validates the Prometheus config file before you load it. |
| `promtool check rules <file>.yml` | Validates rule files: PromQL syntax, YAML structure, duplicate rules. |
| `promtool test rules <test>.yml` | Runs rule unit tests: feeds made-up series in and checks which alerts fire, when, with which labels. |
| `curl -X POST localhost:9090/-/reload` | Tells Prometheus to reload its config and rules without restarting. Works because the lab enables `--web.enable-lifecycle`. |
| `kubectl -n monitoring port-forward svc/kps-prometheus 9090:9090` | Opens the cluster's Prometheus at http://localhost:9090. Check Status → Targets and Status → Rules. |
| `kubectl -n monitoring logs prometheus-kps-prometheus-0 -c prometheus \| grep -i rule` | Errors loading rules on the cluster. |

### PromQL used this week (type these in Prometheus or Grafana Explore)

| Query | What it shows |
|---|---|
| `http_requests_total{service="orders", status=~"5.."}` | Selects series by label. `=` exact, `!=` not, `=~` regex, `!~` not regex. |
| `http_requests_total[5m]` | A range vector: every sample of the last 5 minutes. Functions like `rate()` need one. |
| `http_requests_total offset 1d` | The same series as it was 24 hours ago. |
| `sum by (service) (rate(http_requests_total[5m]))` | Requests per second per service (the R in RED). `rate()` turns an ever-growing counter into a per-second rate. |
| `sum by (service) (rate(http_requests_total{status=~"5.."}[5m])) / sum by (service) (rate(http_requests_total[5m]))` | Error ratio per service (the E in RED). |
| `histogram_quantile(0.95, sum by (service, le) (rate(http_request_duration_seconds_bucket[5m])))` | p95 latency per service (the D in RED). Keep `le` in the `by` list. |
| `topk(5, histogram_quantile(0.95, sum by (service, route, le) (rate(http_request_duration_seconds_bucket[5m]))))` | The five slowest routes. |
| `sum(rate(http_request_duration_seconds_bucket{service="frontend",le="0.3"}[5m])) / sum(rate(http_request_duration_seconds_count{service="frontend"}[5m]))` | Share of requests faster than 300 ms. Exact because 0.3 is a bucket boundary. |
| `service:http_errors:ratio_rate5m > 0.05 and service:http_requests:rate5m > 0.1` | Error ratio above 5% only where there is real traffic. Uses the recording rules. |
| `sum by (service) (rate(http_requests_total[5m])) * on(service) group_left(version) app_info` | Adds the running version to each service's rate (a join). |
| `sum by (service, dependency, outcome) (rate(dependency_requests_total{outcome!="success"}[5m]))` | Which downstream call is failing, and how (timeout, error). |
| `shop:orders_placed:rate5m * 60` | Orders per minute, a business metric. |
| `topk(10, count by (__name__) ({__name__=~".+"}))` | The ten metrics with the most series: where cardinality (and memory) goes. |
| `sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="shop"}[5m]))` | CPU cores used per pod (cAdvisor metric). |
| `sum by (pod) (container_memory_working_set_bytes{namespace="shop", container!=""})` | Memory per pod: the number the OOM killer looks at. |
| `kube_deployment_status_replicas_available{namespace="shop"} / kube_deployment_spec_replicas{namespace="shop"}` | Share of wanted replicas that are available (kube-state-metrics). |
| `increase(kube_pod_container_status_restarts_total{namespace="shop"}[1h]) > 0` | Containers that restarted in the last hour. |

---

## 4. Alertmanager and amtool

| Command | What it does |
|---|---|
| `amtool --alertmanager.url=http://localhost:9093 alert query` | Lists the alerts Alertmanager has right now. |
| `amtool --alertmanager.url=http://localhost:9093 silence add alertname=ShopHighLatency --duration=2h --comment="load test"` | Silences one alert for two hours, with a reason. Always give a duration and a comment. |
| `amtool config routes test --config.file=observability/alertmanager/alertmanager.yml severity=page service=orders` | Shows which receiver an alert with these labels would go to. Use it to test routing changes before deploying. |
| `kubectl -n monitoring port-forward svc/kps-alertmanager 9093:9093` | Opens the cluster's Alertmanager at http://localhost:9093. |
| `docker compose ... logs -f alert-sink` | Follows the alert sink, which prints every notification it gets (it stands in for email and chat). Use the compose `-f` files from `make obs-up`. |

---

## 5. Grafana

| Command | What it does |
|---|---|
| `docker compose ... restart grafana` | Restarts local Grafana so it reloads provisioned dashboards after `make dashboards`. |
| `docker compose logs grafana \| grep -i dashboard` | Errors loading dashboard files locally. |
| `kubectl -n monitoring logs deploy/kps-grafana -c grafana-sc-dashboard` | On the cluster, the sidecar that loads dashboards from ConfigMaps. Its log shows whether yours was picked up. |

---

## 6. Kubernetes: ServiceMonitors and rules

| Command | What it does |
|---|---|
| `kubectl -n monitoring get pods` | Are Prometheus, Alertmanager, Grafana and the exporters running? |
| `kubectl get servicemonitors,prometheusrules -A` | Scrape configs (ServiceMonitor) and rule sets (PrometheusRule) the operator knows about. |
| `kubectl get prometheus -n monitoring -o yaml \| grep -A3 serviceMonitorSelector` | Which labels a ServiceMonitor needs to be picked up. The most common reason a target never appears. |
| `kubectl -n shop get svc --show-labels` | The Services' labels, to compare with the ServiceMonitor's selector. |

---

## 7. CI

This week's `ci.yml` keeps the week-2 steps (`ruff check`, `pytest -q`, `helm lint`, `helm template`, kubeconform)
and now covers the chart's monitoring templates too. Run `make rules-test` locally before pushing rule changes.
