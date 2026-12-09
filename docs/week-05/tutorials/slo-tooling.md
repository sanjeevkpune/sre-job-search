# Tutorial: SLO tooling landscape

You built your own generator so you understand the mechanics. In a job you will meet these:

| Tool | What it is | Notes |
|---|---|---|
| **Sloth** | CLI/Kubernetes operator: SLO YAML → Prometheus recording rules + multi-window burn alerts | `slo/sloth/shop-sloth.yaml` has our SLOs in its format; `sloth generate -i …` |
| **Pyrra** | Kubernetes operator + UI for SLOs on Prometheus | nice budget UI; `ServiceLevelObjective` CRD |
| **OpenSLO** | vendor-neutral SLO specification (YAML) | portable definitions; tooling converts to Sloth/vendors |
| **Grafana SLO** (Grafana Cloud) | managed SLOs on Prometheus/Mimir data | generates rules and dashboards |
| **Google Cloud / Datadog / New Relic / Dynatrace / Honeycomb SLOs** | built into the vendor platform | easy, but locked to the vendor's data |
| **Amazon CloudWatch Application Signals** | SLOs on CloudWatch metrics or Application Signals (OTel-based) service metrics, with burn-rate alarms | the AWS-native option; works with ADOT/OTel instrumentation |
| **Nobl9** | SaaS dedicated to SLOs across many data sources | enterprise SLO programmes |

## Choosing

- Already on Prometheus + Kubernetes → Sloth or Pyrra.
- AWS-native shop with CloudWatch → Application Signals SLOs.
- Many data sources and an SLO programme across teams → a dedicated platform.
- Whatever you choose: keep SLO definitions **in Git**, generated rules **tested**, and the **policy** written down. The tool is the easy part.

## CloudWatch Application Signals SLO sketch (for interviews)

1. Enable Application Signals on the EKS cluster (add-on) and instrument services with the ADOT/OTel SDK.
2. Create an SLO on a service operation: SLI "availability" or "latency p99 < 300 ms", goal 99.5 %, rolling 30 days.
3. CloudWatch creates the attainment and burn-rate metrics; add burn-rate alarms → SNS → PagerDuty/Slack.
4. Terraform: `aws_applicationsignals_service_level_objective` (check the provider docs for the current resource name and fields).
