# Week 9 troubleshooting scenarios

### 1. The Cost dashboard is empty
- Are the rules loaded? Prometheus → Status → Rules: look for group `cost-allocation.rules`. In compose the rules directory is mounted from `deploy/helm/sre-shop/files/prometheus`; on Kubernetes the chart's `PrometheusRule` `sre-shop-cost` needs the `release: kps` label (`kubectl -n shop get prometheusrule`).
- Raw inputs present? `container_cpu_usage_seconds_total{namespace="shop"}` (Kubernetes) or `container_cpu_usage_seconds_total{container_label_com_docker_compose_service!=""}` (compose: cAdvisor running?).
- Recording rules need one evaluation interval plus the `[5m]` rate window before values appear.

### 2. Compose shows cost but idle is always zero
- By design: compose has no resource requests, so allocated = used and idle has nothing to compare. Idle and the "whole cluster" panels are Kubernetes only.

### 3. A service is missing from the cost panels on Kubernetes
- The usage rules match `container=~"frontend|catalog|orders|incidentbot"`. A new service needs adding to the regex.
- `kube_pod_container_resource_requests` missing → kube-state-metrics not scraped or the namespace isn't `shop`.
- The `container` label is the container name in the pod spec, not the Deployment name; keep them equal.

### 4. The numbers don't match OpenCost
- Expected within 10-20%: shared costs added by us, node prices from the AWS price list in OpenCost, PVs, sidecars, different windows. See tutorials/opencost.md "Reconciling". Compare over the same 24 h with the same scope.

### 5. Prometheus cost × 730 doesn't match the monthly bill
- The model prices capacity at on-demand; the bill has Spot, Savings Plans, credits, data transfer, EBS, CloudWatch, ECR. The cluster wasn't up 730 hours (`make down` at night): use `sum_over_time` of hourly cost over the month for "what we actually used". Reconcile one day, not a projection.

### 6. Tags are on the resources but not in Cost Explorer
- Not activated as cost allocation tags (`enable_cost_allocation_tags = true` in bootstrap), or activated less than 24 hours ago. Activation is not retroactive.
- `terraform apply` fails with "tag key not found": the key hasn't yet appeared on any billed resource. Deploy tagged resources, wait up to a day, apply again.
- Case mismatch: `Costcenter` vs `CostCenter` are different keys.

### 7. Large `(untagged)` share
- `finops/athena/cur2-queries.sql` query 3 lists the untagged resources. Usual suspects: EBS volumes and ENIs from EKS nodes, load balancers created by the AWS Load Balancer Controller (`--default-tags`), NAT data processing, data transfer, the EKS control plane fee before tags propagate, support plan, tax. Fix at the source, or allocate untaggable lines with a cost category.

### 8. `make tag-check` flags a resource that does have tags
- It reads `tags_all` from the plan: the provider's default_tags must be set on the provider that creates the resource (an aliased provider like `aws.us_east_1` needs its own `default_tags`).
- Modules that create resources through a nested provider config may ignore default_tags; pass `tags` to the module.
- `after_unknown.tags_all` = true (tags computed at apply) is skipped, not flagged.

### 9. `ce_report.py` fails with AccessDenied or returns nothing
- Needs `ce:GetCostAndUsage`. In an organisation, member accounts may be blocked from Cost Explorer by the management account's settings.
- Cost Explorer must be enabled once in the console (first time takes up to 24 h to prepare data).
- Group by a tag that isn't activated returns everything under the empty value, i.e. 100% untagged.
- Each call costs $0.01: don't put it in a tight loop or a dashboard refresh.

### 10. The CUR export bucket stays empty
- First delivery can take up to 24 hours.
- Bucket policy must allow `bcm-data-exports.amazonaws.com` (and `billingreports.amazonaws.com`) with `aws:SourceAccount`; the export is created from us-east-1 but the bucket can be in any region (`s3_region`).
- Split cost allocation rows missing: turn on "Split cost allocation data" for EKS in Billing preferences; it applies from then on, and the cluster needs to run while it's on.

### 11. Athena query fails with "Key not present in map"
- `resource_tags['user_component']` fails when any row lacks the key. Use `element_at(resource_tags, 'user_component')`, which returns NULL.
- Not sure about a key's spelling? Run query 7 (`map_keys`) to list the keys in your export.

### 12. Athena queries are slow or cost more than expected
- Filter on the partition column `billing_period` in every query; select only the columns you need (Parquet is columnar). Check "Data scanned" in the console.

### 13. `ShopUnitCostRegression` fired, but nothing changed in the cluster
- Check order volume: a drop in orders (holiday, outage upstream, marketing campaign ended) raises unit cost with the same capacity. That's a valid signal for capacity planning, not waste. See the runbook.

### 14. Cost anomaly email never arrives
- Email subscribers need no confirmation (SNS subscribers do). Check spam, the threshold (`anomaly_threshold_usd`), and history: the model needs about 10 days of data. Daily frequency means one digest per day, not an instant alert.

### 15. OpenCost UI port-forward conflicts with Prometheus
- Both use local port 9090. Port-forward Prometheus elsewhere: `kubectl -n monitoring port-forward svc/kps-prometheus 9091:9090` and run `make showback PROM=http://localhost:9091`.
