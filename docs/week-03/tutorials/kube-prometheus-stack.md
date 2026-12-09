# Tutorial: kube-prometheus-stack on EKS

## 1. What the chart installs

| Component | Job |
|---|---|
| Prometheus Operator | manages Prometheus/Alertmanager from CRDs |
| Prometheus | scrapes everything selected by ServiceMonitors/PodMonitors |
| Alertmanager | routing/notification |
| Grafana (+ sidecars) | dashboards; loads dashboards and data sources from labelled ConfigMaps |
| kube-state-metrics | Kubernetes object state as metrics (`kube_deployment_status_replicas_available`, restarts, pod phases) |
| node-exporter (DaemonSet) | node CPU, memory, disk, network |
| default rules + dashboards | ~100 battle-tested alerts (KubePodCrashLooping, KubeNodeNotReady, CPUThrottlingHigh…) and Kubernetes dashboards |

kubelet/cAdvisor metrics (`container_cpu_usage_seconds_total`, `container_memory_working_set_bytes`) are scraped through the kubelet ServiceMonitor.

## 2. The CRDs

```yaml
ServiceMonitor   # "scrape Services with these labels on port X at path Y"
PodMonitor       # same, for pods without a Service
PrometheusRule   # recording + alert rules (same YAML as a rule file under spec:)
AlertmanagerConfig  # namespaced routing fragments
```

**Selection gotcha:** Prometheus only picks up ServiceMonitors/PrometheusRules matching its selectors. Our values set `serviceMonitorSelector` and `ruleSelector` to `release: kps`, and our chart adds `release: kps` (`monitoring.prometheusRelease`). Missing that label is the #1 reason "my ServiceMonitor is ignored".

## 3. Install and use

```bash
make monitoring                              # helm install kps ... -f observability/k8s/kube-prometheus-stack-values.yaml
kubectl -n monitoring get pods
kubectl get servicemonitors,prometheusrules -A
make grafana                                 # port-forward, admin / admin-lab-only
kubectl -n monitoring port-forward svc/kps-prometheus 9090:9090
kubectl -n monitoring port-forward svc/kps-alertmanager 9093:9093
```

Check targets: Prometheus UI → Status → Targets → `serviceMonitor/shop/orders/0`.

## 4. EKS specifics

- The control plane (etcd, scheduler, controller-manager) is managed by AWS and not scrapeable: disabled in our values. API server metrics are available.
- `kube-proxy` metrics bind to localhost by default on EKS: disabled.
- Storage: our lab uses emptyDir (data lost on pod restart). Production: a gp3 PVC, retention by size, and remote write to Amazon Managed Service for Prometheus (AMP) or Mimir/Thanos for long-term and multi-cluster views. Grafana: Amazon Managed Grafana or self-hosted.
- Sizing: Prometheus memory grows with active series. Watch `prometheus_tsdb_head_series`.

## 5. Alternatives you should be able to compare

| Option | Pros | Cons |
|---|---|---|
| kube-prometheus-stack (self-managed) | free, standard, full control | you operate it (storage, HA, upgrades) |
| AMP + Amazon Managed Grafana | no servers, scales, IAM auth | cost per sample ingested/query; still need collectors |
| CloudWatch Container Insights | native, quick to start | cost at scale, less flexible queries, PromQL limited |
| Datadog / New Relic / Dynatrace | turnkey, APM included | expensive, vendor lock-in |
