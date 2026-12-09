#!/usr/bin/env python3
"""Generates the Grafana dashboards as JSON ("dashboards as code").

    python3 observability/grafana/build_dashboards.py

Writes into deploy/helm/sre-shop/files/dashboards/, which both Docker Compose
(mounted) and Kubernetes (ConfigMap picked up by the Grafana sidecar) use.
Edit the panels here, not in the JSON, so changes are reviewed in Git.
"""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "deploy/helm/sre-shop/files/dashboards"
DS = {"type": "prometheus", "uid": "${datasource}"}


class Layout:
    def __init__(self):
        self.y = 0
        self.x = 0
        self.next_id = 1

    def place(self, w: int, h: int) -> dict:
        if self.x + w > 24:
            self.x, self.y = 0, self.y + h
        pos = {"x": self.x, "y": self.y, "w": w, "h": h}
        self.x += w
        return pos

    def newline(self, h: int):
        self.x, self.y = 0, self.y + h


def target(expr: str, legend: str = "", ref: str = "A") -> dict:
    return {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref}


def timeseries(lay: Layout, title: str, targets: list[dict], unit: str = "short", w: int = 12, h: int = 8,
               desc: str = "", thresholds: list[tuple[str, float | None]] | None = None) -> dict:
    steps = [{"color": c, "value": v} for c, v in (thresholds or [("green", None)])]
    p = {
        "id": lay.next_id, "type": "timeseries", "title": title, "description": desc, "datasource": DS,
        "gridPos": lay.place(w, h), "targets": targets,
        "fieldConfig": {"defaults": {"unit": unit, "custom": {"lineWidth": 1, "fillOpacity": 10},
                                     "thresholds": {"mode": "absolute", "steps": steps}}, "overrides": []},
        "options": {"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull", "max"]},
                    "tooltip": {"mode": "multi"}},
    }
    lay.next_id += 1
    return p


def stat(lay: Layout, title: str, expr: str, unit: str = "short", w: int = 6, h: int = 4,
         thresholds: list[tuple[str, float | None]] | None = None, desc: str = "") -> dict:
    steps = [{"color": c, "value": v} for c, v in (thresholds or [("green", None)])]
    p = {
        "id": lay.next_id, "type": "stat", "title": title, "description": desc, "datasource": DS,
        "gridPos": lay.place(w, h), "targets": [target(expr)],
        "fieldConfig": {"defaults": {"unit": unit, "thresholds": {"mode": "absolute", "steps": steps}}, "overrides": []},
        "options": {"colorMode": "background", "graphMode": "area", "reduceOptions": {"calcs": ["lastNotNull"]}},
    }
    lay.next_id += 1
    return p


def row(lay: Layout, title: str) -> dict:
    lay.newline(0) if lay.x == 0 else lay.newline(8)
    p = {"id": lay.next_id, "type": "row", "title": title, "collapsed": False, "gridPos": {"x": 0, "y": lay.y, "w": 24, "h": 1}}
    lay.next_id += 1
    lay.y += 1
    return p


def dashboard(uid: str, title: str, panels: list[dict], variables: list[dict], tags: list[str]) -> dict:
    ds_var = {"name": "datasource", "type": "datasource", "query": "prometheus", "current": {"text": "Prometheus", "value": "prometheus"}}
    return {
        "uid": uid, "title": title, "tags": tags, "timezone": "browser", "schemaVersion": 39, "version": 1,
        "refresh": "30s", "time": {"from": "now-1h", "to": "now"},
        "templating": {"list": [ds_var, *variables]}, "panels": panels,
        "annotations": {"list": [{
            "name": "Deployments", "datasource": DS, "enable": True, "iconColor": "blue",
            "expr": 'changes(app_info[2m]) > 0', "titleFormat": "deploy {{service}} {{version}}",
        }]},
    }


def overview() -> dict:
    lay = Layout()
    panels = [
        row(lay, "Shop health (golden signals)"),
        stat(lay, "Requests / s (all services)", "sum(service:http_requests:rate5m)", "reqps"),
        stat(lay, "Error ratio (frontend)", 'service:http_errors:ratio_rate5m{service="frontend"} or vector(0)', "percentunit",
             thresholds=[("green", None), ("orange", 0.01), ("red", 0.05)]),
        stat(lay, "p95 latency (frontend)", 'service:http_request_duration_seconds:p95_5m{service="frontend"}', "s",
             thresholds=[("green", None), ("orange", 0.3), ("red", 0.5)]),
        stat(lay, "Targets up", 'sum(up{job=~"frontend|catalog|orders"})', "short",
             thresholds=[("red", None), ("orange", 2), ("green", 3)]),
        row(lay, "RED by service"),
        timeseries(lay, "Rate: requests / s", [target("service:http_requests:rate5m", "{{service}}")], "reqps"),
        timeseries(lay, "Errors: 5xx ratio", [target("service:http_errors:ratio_rate5m", "{{service}}")], "percentunit",
                   thresholds=[("green", None), ("red", 0.05)]),
        timeseries(lay, "Duration: p95", [target("service:http_request_duration_seconds:p95_5m", "{{service}}")], "s"),
        timeseries(lay, "Duration: p50 / p99 (frontend)", [
            target('service:http_request_duration_seconds:p50_5m{service="frontend"}', "p50", "A"),
            target('service:http_request_duration_seconds:p99_5m{service="frontend"}', "p99", "B"),
        ], "s"),
        row(lay, "Dependencies"),
        timeseries(lay, "Dependency error ratio", [target("service_dependency:dependency_errors:ratio_rate5m", "{{service}} → {{dependency}}")],
                   "percentunit"),
        timeseries(lay, "Dependency p95 latency", [target(
            "histogram_quantile(0.95, sum by (service, dependency, le) (rate(dependency_request_duration_seconds_bucket[5m])))",
            "{{service}} → {{dependency}}")], "s"),
        row(lay, "Business"),
        timeseries(lay, "Orders / min", [
            target("shop:orders_placed:rate5m * 60", "placed", "A"),
            target("shop:orders_failed:rate5m * 60", "failed: {{result}}", "B"),
        ], "short"),
        timeseries(lay, "Stock by product", [target("catalog_stock_units", "{{product_id}}")], "short"),
    ]
    return dashboard("sre-shop-overview", "sre-shop / Overview", panels, [], ["sre-shop", "red"])


def service_detail() -> dict:
    lay = Layout()
    svc_var = {"name": "service", "type": "query", "datasource": DS, "query": "label_values(app_info, service)",
               "refresh": 2, "current": {"text": "orders", "value": "orders"}}
    s = '{service="$service"}'
    panels = [
        row(lay, "$service: RED by route"),
        timeseries(lay, "Requests / s by route and status", [target(f"service_route:http_requests:rate5m{s}", "{{route}} {{status}}")], "reqps"),
        timeseries(lay, "p95 by route", [target(
            f"histogram_quantile(0.95, sum by (route, le) (rate(http_request_duration_seconds_bucket{s}[5m])))", "{{route}}")], "s"),
        {
            "id": 90, "type": "heatmap", "title": "Latency distribution (heatmap)", "datasource": DS, "gridPos": lay.place(12, 8),
            "targets": [{**target(f"sum by (le) (increase(http_request_duration_seconds_bucket{s}[1m]))", "{{le}}"), "format": "heatmap"}],
            "options": {"calculate": False, "yAxis": {"unit": "s"}, "color": {"scheme": "Oranges"}},
        },
        timeseries(lay, "In-flight requests", [target(f"sum(http_requests_in_progress{s})", "in flight")], "short"),
        row(lay, "$service: saturation (USE)"),
        timeseries(lay, "CPU (cores)", [target(
            'sum by (pod) (rate(container_cpu_usage_seconds_total{container="$service"}[5m]))', "{{pod}}")], "short",
            desc="Kubernetes (cAdvisor via kubelet). In Docker Compose use the cadvisor job."),
        timeseries(lay, "Memory working set", [target(
            'sum by (pod) (container_memory_working_set_bytes{container="$service"})', "{{pod}}")], "bytes"),
        timeseries(lay, "CPU throttling ratio", [target(
            'sum by (pod) (rate(container_cpu_cfs_throttled_periods_total{container="$service"}[5m]))'
            ' / sum by (pod) (rate(container_cpu_cfs_periods_total{container="$service"}[5m]))', "{{pod}}")], "percentunit"),
        timeseries(lay, "Restarts (1h)", [target(
            'sum by (pod) (increase(kube_pod_container_status_restarts_total{container="$service"}[1h]))', "{{pod}}")], "short"),
    ]
    return dashboard("sre-shop-service", "sre-shop / Service detail", panels, [svc_var], ["sre-shop", "use"])


def slo_dashboard() -> dict:
    lay = Layout()
    slo_var = {"name": "slo", "type": "query", "datasource": DS, "query": "label_values(slo:objective:ratio, slo)",
               "refresh": 2, "includeAll": False, "current": {"text": "shop-availability", "value": "shop-availability"}}
    s = '{slo="$slo"}'
    panels = [
        row(lay, "$slo"),
        stat(lay, "Objective", f"slo:objective:ratio{s}", "percentunit", w=4),
        stat(lay, "SLI (30d)", f"1 - slo:sli_error:ratio_rate30d{s}", "percentunit", w=5,
             thresholds=[("red", None), ("green", 0.99)]),
        stat(lay, "Error budget remaining (30d)", f"slo:error_budget_remaining:ratio{s}", "percentunit", w=5,
             thresholds=[("red", None), ("orange", 0.25), ("green", 0.5)],
             desc="1 = untouched, 0 = spent, below 0 = SLO breached. Below 25%: slow down risky changes."),
        stat(lay, "Burn rate (1h)", f"slo:burn_rate:1h{s}", "short", w=5,
             thresholds=[("green", None), ("orange", 1), ("red", 6)], desc="1 = spending exactly the budget. 14.4 pages."),
        stat(lay, "Burn rate (6h)", f"slo:burn_rate:6h{s}", "short", w=5,
             thresholds=[("green", None), ("orange", 1), ("red", 6)]),
        row(lay, "History"),
        timeseries(lay, "Error ratio by window", [
            target(f"slo:sli_error:ratio_rate5m{s}", "5m", "A"),
            target(f"slo:sli_error:ratio_rate1h{s}", "1h", "B"),
            target(f"slo:sli_error:ratio_rate6h{s}", "6h", "C"),
            target(f"slo:error_budget:ratio{s}", "budget (1x burn)", "D"),
        ], "percentunit"),
        timeseries(lay, "Error budget remaining", [target(f"slo:error_budget_remaining:ratio{s}", "remaining")], "percentunit",
                   thresholds=[("red", None), ("orange", 0.25), ("green", 0.5)]),
        timeseries(lay, "Burn rate", [target(f"slo:burn_rate:1h{s}", "1h", "A"), target(f"slo:burn_rate:6h{s}", "6h", "B")], "short",
                   thresholds=[("green", None), ("orange", 6), ("red", 14.4)]),
        {
            "id": 99, "type": "table", "title": "All SLOs", "datasource": DS, "gridPos": lay.place(12, 8),
            "targets": [{**target("slo:error_budget_remaining:ratio"), "format": "table", "instant": True}],
            "fieldConfig": {"defaults": {"unit": "percentunit"}, "overrides": []},
        },
    ]
    return dashboard("sre-shop-slo", "sre-shop / SLOs and error budgets", panels, [slo_var], ["sre-shop", "slo"])


def incidents_dashboard() -> dict:
    """Week 7: incident-bot metrics. MTTA/MTTM are lagging indicators: review them monthly."""
    lay = Layout()
    panels = [
        row(lay, "Now"),
        stat(lay, "Open SEV1", 'sum(incidents_open{severity="SEV1"}) or vector(0)', w=6,
             thresholds=[("green", None), ("red", 1)]),
        stat(lay, "Open SEV2", 'sum(incidents_open{severity="SEV2"}) or vector(0)', w=6,
             thresholds=[("green", None), ("orange", 1)]),
        stat(lay, "Open SEV3/4", 'sum(incidents_open{severity=~"SEV3|SEV4"}) or vector(0)', w=6),
        stat(lay, "Incidents (7d)", "sum(increase(incidents_total[7d])) or vector(0)", w=6),
        row(lay, "Response"),
        timeseries(lay, "Median time to acknowledge (by severity)", [
            target("histogram_quantile(0.5, sum by (le, severity) (rate(incident_time_to_acknowledge_seconds_bucket[7d])))",
                   "{{severity}}")], "s", desc="Paging works when this is minutes, not tens of minutes."),
        timeseries(lay, "Median time to mitigate (by severity)", [
            target("histogram_quantile(0.5, sum by (le, severity) (rate(incident_time_to_mitigate_seconds_bucket[7d])))",
                   "{{severity}}")], "s", desc="From impact start (first alert's startsAt) to mitigation."),
        timeseries(lay, "Alert notifications by outcome", [
            target("sum by (outcome) (rate(incident_alerts_total[15m]))", "{{outcome}}")], "reqps",
            desc="duplicate/correlated = noise the bot absorbed instead of paging again."),
        timeseries(lay, "Incidents declared", [
            target("sum by (severity, source) (increase(incidents_total[1h]))", "{{severity}} {{source}}")], "short"),
    ]
    return dashboard("sre-shop-incidents", "sre-shop / Incidents", panels, [], ["sre-shop", "incidents"])


def cost_dashboard() -> dict:
    """Week 9: cost per microservice and unit economics (rules: files/prometheus/shop-cost.yml)."""
    lay = Layout()
    panels = [
        row(lay, "Now (projected to a 730-hour month)"),
        stat(lay, "Shop cost / month", "sum(service:cost_total:usd_per_month)", "currencyUSD", w=6),
        stat(lay, "Cost per 1,000 orders", "cost:usd_per_1k_orders:1h", "currencyUSD", w=6,
             desc="Total cost per hour / orders per hour x 1000. The number to show the business."),
        stat(lay, "Idle (reserved, unused) / month", "sum(service:cost_idle:usd_per_hour) * 730", "currencyUSD", w=6,
             thresholds=[("green", None), ("orange", 5), ("red", 20)],
             desc="Requests above usage. Kubernetes only. Week 10 right-sizes this."),
        stat(lay, "Shared (control plane, NAT) / month", "scalar(cost:shared_fixed:usd_per_hour) * 730", "currencyUSD", w=6),
        row(lay, "Per service"),
        timeseries(lay, "Cost per service (USD/h, incl. shared share)", [
            target("service:cost_total:usd_per_hour", "{{service}}")], "currencyUSD"),
        {
            "id": 98, "type": "piechart", "title": "Share of monthly cost", "datasource": DS,
            "gridPos": lay.place(12, 8),
            "targets": [{**target("service:cost_total:usd_per_month", "{{service}}"), "instant": True}],
            "fieldConfig": {"defaults": {"unit": "currencyUSD"}, "overrides": []},
            "options": {"legend": {"displayMode": "table", "placement": "right", "values": ["value", "percent"]},
                        "reduceOptions": {"calcs": ["lastNotNull"]}, "pieType": "donut"},
        },
        timeseries(lay, "Requests vs usage: CPU cores", [
            target("service:cpu_requests:cores", "{{service}} requested", "A"),
            target("service:cpu_usage:cores", "{{service}} used", "B")], "short",
            desc="A big gap = paying for reserved capacity nobody uses."),
        timeseries(lay, "Idle cost per service (USD/h)", [
            target("service:cost_idle:usd_per_hour", "{{service}}")], "currencyUSD"),
        row(lay, "Whole cluster (Kubernetes only)"),
        stat(lay, "Worker nodes / month", "cost:node_capacity:usd_per_hour * 730", "currencyUSD", w=8,
             desc="Node capacity priced with the same unit prices as the services."),
        stat(lay, "Allocated to shop / node cost", "sum(service:cost_allocated:usd_per_hour) / cost:node_capacity:usd_per_hour",
             "percentunit", w=8, thresholds=[("red", None), ("orange", 0.3), ("green", 0.6)],
             desc="Low = the nodes are mostly system pods, monitoring and empty space."),
        stat(lay, "System, monitoring, free / month", "cost:cluster_unallocated:usd_per_hour * 730", "currencyUSD", w=8),
        row(lay, "Unit economics"),
        timeseries(lay, "Cost per 1,000 orders", [target("cost:usd_per_1k_orders:1h", "per 1k orders")], "currencyUSD"),
        timeseries(lay, "Cost per 1 million requests", [target("cost:usd_per_1m_requests:1h", "per 1M requests")], "currencyUSD"),
    ]
    return dashboard("sre-shop-cost", "sre-shop / Cost", panels, [], ["sre-shop", "finops"])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    dashboards = {"shop-overview.json": overview(), "shop-service-detail.json": service_detail(), "shop-slo.json": slo_dashboard(),
                  "shop-incidents.json": incidents_dashboard(), "shop-cost.json": cost_dashboard()}
    for name, dash in dashboards.items():
        (OUT / name).write_text(json.dumps(dash, indent=2) + "\n")
        print(f"wrote {OUT / name}")


if __name__ == "__main__":
    main()
